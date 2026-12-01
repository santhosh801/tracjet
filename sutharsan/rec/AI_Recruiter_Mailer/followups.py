"""
Sent & Follow-up tracker (company / business-proposal mode).

Every sent email keeps its Message-ID.  Replies, bounces and "STOP" answers are found by reading
the sender's Gmail over IMAP (same 16-character App Password).  A reminder is sent ONLY when the
user sets one, at most ONCE per company, as "Re: <subject>" in the same Gmail thread, and only
after a fresh reply check right before sending.  No reply after the reminder → Closed for good.
"""
import email
import imaplib
import logging
import random
import re
import time
from datetime import datetime, timedelta
from email.header import decode_header, make_header
from email.utils import make_msgid, parseaddr, parsedate_to_datetime

import candidate_store as cs
import database as db
from settings import load_settings

logger = logging.getLogger(__name__)

FMT = "%Y-%m-%d %H:%M:%S"
DEFAULT_WAIT_MINUTES = 3 * 24 * 60  # Day 3 = 3 full days after the original email
TABS = ["Today", "Day 1", "Day 2", "Day 3+", "Reminder Scheduled", "Reminder Sent", "Replied", "Closed"]
REPLIED, BOUNCED, STOP = "replied", "bounced", "stop"
SCHEDULED, SENT, NOT_NEEDED = "scheduled", "sent", "not_needed"
REMINDER_GAP = (60, 180)  # random 1-3 min between reminders
# a reply from the same domain counts — but never for public mailbox providers
FREEMAIL = {"gmail.com", "googlemail.com", "yahoo.com", "yahoo.co.in", "outlook.com", "hotmail.com", "live.com",
            "rediffmail.com", "icloud.com", "aol.com", "zoho.com", "protonmail.com", "proton.me", "ymail.com"}
_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def _now() -> datetime:
    return datetime.now()


def _ts(dt: datetime) -> str:
    return dt.strftime(FMT)


def _parse(ts) -> datetime | None:
    try:
        return datetime.strptime(ts, FMT) if ts else None
    except (TypeError, ValueError):
        return None


def wait_minutes() -> int:
    """Reminder wait (default 3 days).  A small test value (e.g. 3) makes the whole cycle run in minutes."""
    try:
        return max(1, int(load_settings().get("followup_wait_minutes") or DEFAULT_WAIT_MINUTES))
    except (TypeError, ValueError):
        return DEFAULT_WAIT_MINUTES


def reminder_mode() -> str:
    return "auto" if load_settings().get("reminder_mode") == "auto" else "ask"


# ── State of one sent email ──────────────────────────────────────────────
def days_since(r: dict, now: datetime | None = None) -> int:
    """Whole "days" since sending — a day is a third of the reminder wait (24 h by default)."""
    sent = _parse(r.get("sent_at"))
    if not sent:
        return 0
    unit = timedelta(minutes=wait_minutes() / 3)
    return max(0, int(((now or _now()) - sent) / unit))


def tab_of(r: dict, now: datetime | None = None) -> str:
    now = now or _now()
    if r.get("reply_status") in (REPLIED, BOUNCED, STOP):
        return "Replied"
    if r.get("followup_closed"):
        return "Closed"
    if r.get("reminder_status") == SENT:
        sent = _parse(r.get("reminder_sent_at"))
        # no reply a full wait after the one reminder → Closed, never emailed again
        if sent and now - sent >= timedelta(minutes=wait_minutes()):
            return "Closed"
        return "Reminder Sent"
    if r.get("reminder_status") == SCHEDULED:
        return "Reminder Scheduled"
    d = days_since(r, now)
    return "Day 3+" if d >= 3 else ("Day 2" if d == 2 else ("Day 1" if d == 1 else "Today"))


def reply_label(r: dict) -> str:
    return {REPLIED: "🟢 Replied", BOUNCED: "🔴 Bounced", STOP: "⛔ STOP"}.get(r.get("reply_status") or "",
                                                                             "⚪ No reply")


def reminder_label(r: dict) -> str:
    st = r.get("reminder_status") or ""
    if st == SCHEDULED:
        return f"⏳ Scheduled ({(r.get('reminder_due_at') or '')[:16]})"
    if st == SENT:
        return f"✅ Sent ({(r.get('reminder_sent_at') or '')[:16]})"
    if st == NOT_NEEDED:
        return "🚫 Not needed"
    return "—"


def sent_rows(cid) -> list[dict]:
    return [r for r in db.get_all_recruiters(cid) if r.get("status") == "Sent" and r.get("sent_at")]


def rows_for_tab(cid, tab: str, now: datetime | None = None) -> list[dict]:
    now = now or _now()
    return [r for r in sent_rows(cid) if tab_of(r, now) == tab]


def tab_counts(cid, now: datetime | None = None) -> dict:
    now = now or _now()
    counts = {t: 0 for t in TABS}
    for r in sent_rows(cid):
        counts[tab_of(r, now)] += 1
    return counts


def can_remind(r: dict, now: datetime | None = None) -> bool:
    return (not r.get("reply_status") and not r.get("followup_closed") and not r.get("reminder_status")
            and tab_of(r, now) in ("Today", "Day 1", "Day 2", "Day 3+"))


def needs_action(cid, now: datetime | None = None) -> list[dict]:
    """Sent 3+ days ago, no reply, no reminder set, not Closed, not snoozed."""
    now = now or _now()
    out = []
    for r in sent_rows(cid):
        snooze = _parse(r.get("alert_snooze_until"))
        if tab_of(r, now) == "Day 3+" and can_remind(r, now) and not (snooze and snooze > now):
            out.append(r)
    return out


def due_reminders(cid, now: datetime | None = None) -> list[dict]:
    now = now or _now()
    return [r for r in sent_rows(cid) if r.get("reminder_status") == SCHEDULED and not r.get("reply_status")
            and not r.get("followup_closed") and (_parse(r.get("reminder_due_at")) or now) <= now]


# ── User actions ─────────────────────────────────────────────────────────
def schedule_reminders(cid, ids, now: datetime | None = None) -> tuple[int, int]:
    """Set the one reminder, due a full wait after the original email.  Returns (scheduled, skipped)."""
    now = now or _now()
    done = skipped = 0
    for rid in ids:
        r = db.get_recruiter(rid)
        if not r or r.get("candidate_id") != cid or not can_remind(r, now):
            skipped += 1
            continue
        due = (_parse(r["sent_at"]) or now) + timedelta(minutes=wait_minutes())
        db.update_record(rid, reminder_status=SCHEDULED, reminder_due_at=_ts(due))
        done += 1
    return done, skipped


def cancel_reminders(ids):
    for rid in ids:
        r = db.get_recruiter(rid)
        if r and r.get("reminder_status") == SCHEDULED:
            db.update_record(rid, reminder_status="", reminder_due_at=None)


def mark_replied(ids):
    """Manual override — the company answered on WhatsApp / phone."""
    for rid in ids:
        r = db.get_recruiter(rid) or {}
        fields = {"reply_status": REPLIED, "replied_at": _ts(_now())}
        if r.get("reminder_status") == SCHEDULED:
            fields["reminder_status"] = NOT_NEEDED
        db.update_record(rid, **fields)


def close(ids):
    """Skip — no reminder, no more emails."""
    for rid in ids:
        r = db.get_recruiter(rid) or {}
        fields = {"followup_closed": 1}
        if r.get("reminder_status") == SCHEDULED:
            fields["reminder_status"] = NOT_NEEDED
        db.update_record(rid, **fields)


def snooze(ids, until: datetime):
    for rid in ids:
        db.update_record(rid, alert_snooze_until=_ts(until))


def save_reminder_body(rid, text: str):
    db.update_record(rid, reminder_body=(text or "").strip() or None)


# ── Reply check over IMAP ────────────────────────────────────────────────
def _decode(v) -> str:
    try:
        return str(make_header(decode_header(v or "")))
    except Exception:
        return v or ""


def _ids(v) -> set:
    return {m.lower() for m in re.findall(r"<[^<>\s]+>", v or "")}


def _plain_text(raw: bytes) -> str:
    """Best-effort text of a (possibly truncated) message."""
    try:
        msg = email.message_from_bytes(raw)
        for part in msg.walk():
            if part.get_content_type() == "text/plain":
                payload = part.get_payload(decode=True)
                if payload:
                    return payload.decode(part.get_content_charset() or "utf-8", errors="replace")
    except Exception:
        pass
    return raw.decode("utf-8", errors="replace")


def fetch_messages(address: str, app_password: str, since: datetime) -> list[dict]:
    """Mail received since `since` (not sent by us) — headers plus the start of the text."""
    M = imaplib.IMAP4_SSL("imap.gmail.com", 993)
    try:
        M.login(address, app_password)
        if M.select('"[Gmail]/All Mail"', readonly=True)[0] != "OK":  # replies that were archived too
            M.select("INBOX", readonly=True)
        day = f"{since.day:02d}-{_MONTHS[since.month - 1]}-{since.year}"
        typ, data = M.search(None, "SINCE", day, "NOT", "FROM", f'"{address}"')
        ids = data[0].split() if typ == "OK" and data and data[0] else []
        out = []
        for i in range(0, len(ids), 100):
            batch = b",".join(ids[i:i + 100])
            typ, resp = M.fetch(batch, "(BODY.PEEK[HEADER] BODY.PEEK[TEXT]<0.4000>)")
            if typ != "OK":
                continue
            parts, num = {}, None
            for item in resp:
                if not isinstance(item, tuple):
                    continue
                head = item[0].lstrip()
                if head[:1].isdigit():  # "12 (BODY[HEADER] {n}" starts a message; " BODY[TEXT]<0> {m}" continues it
                    num = head.split()[0]
                if num is not None:
                    parts.setdefault(num, []).append(item[1] or b"")
            for chunks in parts.values():
                raw = b"\r\n".join(chunks)
                msg = email.message_from_bytes(chunks[0])
                try:
                    when = parsedate_to_datetime(msg.get("Date")).astimezone().replace(tzinfo=None)
                except Exception:
                    when = None
                out.append({"from": parseaddr(msg.get("From") or "")[1].lower(),
                            "subject": _decode(msg.get("Subject")),
                            "refs": _ids(msg.get("In-Reply-To")) | _ids(msg.get("References")),
                            "date": when, "text": _plain_text(raw)})
        return out
    finally:
        try:
            M.logout()
        except Exception:
            pass


def _new_text(text: str) -> str:
    """The reply's own words — without the quoted original."""
    out = []
    for line in (text or "").splitlines():
        if re.match(r"^\s*(>|On .+wrote:|-{2,}\s*Original Message|From:\s)", line):
            break
        out.append(line)
    return "\n".join(out).strip()


def _domain(addr: str) -> str:
    return (addr or "").rsplit("@", 1)[-1].lower()


def classify(records: list[dict], messages: list[dict], own_address: str = "") -> dict:
    """{record id: (status, when)} for records that got a reply, bounce or STOP."""
    rank = {REPLIED: 1, BOUNCED: 2, STOP: 3}
    found = {}
    own = (own_address or "").lower()
    for m in messages:
        sender = m.get("from") or ""
        if not sender or sender == own:
            continue
        bounce = bool(re.match(r"(mailer-daemon|postmaster)@", sender)) or \
            "delivery status notification" in (m.get("subject") or "").lower()
        text = m.get("text") or ""
        for r in records:
            to = (r.get("email") or "").strip().lower()
            sent = _parse(r.get("sent_at"))
            if not to or (m.get("date") and sent and m["date"] < sent - timedelta(minutes=5)):
                continue
            mids = {x.lower() for x in (r.get("message_id"), r.get("reminder_message_id")) if x}
            threaded = bool(mids & (m.get("refs") or set()))
            if bounce:
                hit = threaded or to in text.lower()
                status = BOUNCED
            else:
                hit = threaded or sender == to or (_domain(sender) == _domain(to) and _domain(to) not in FREEMAIL)
                words = _new_text(text)
                stop = re.search(r"\b(stop|unsubscribe)\b", words, re.I) and len(words) <= 300
                stop = stop or re.fullmatch(r"(re:\s*)*(stop|unsubscribe)", (m.get("subject") or "").strip(), re.I)
                status = STOP if stop else REPLIED
            if hit and rank[status] > rank.get(found.get(r["id"], ("",))[0], 0):
                found[r["id"]] = (status, m.get("date"))
    return found


def check_replies(cid, record_ids=None, fetch=None) -> dict:
    """Read the Gmail inbox and update reply status.  Bounced / STOP go to the do-not-email list."""
    fetch = fetch or fetch_messages
    c = cs.get_candidate(cid)
    rows = sent_rows(cid)
    if record_ids is not None:
        wanted = {int(i) for i in record_ids}
        rows = [r for r in rows if r["id"] in wanted]
    summary = {"checked": len(rows), "replied": 0, "no_reply": 0, "bounced": 0, "stop": 0, "error": ""}
    if not rows:
        return summary
    since = min(_parse(r["sent_at"]) for r in rows) - timedelta(days=1)
    try:
        messages = fetch((c.get("gmail_address") or "").strip(), cs.get_app_password(cid), since)
    except Exception as e:
        summary["error"] = f"Could not read Gmail (IMAP): {str(e)[:200]}"
        return summary
    found = classify(rows, messages, c.get("gmail_address") or "")
    now = _ts(_now())
    for r in rows:
        status, when = found.get(r["id"], (r.get("reply_status") or "", None))
        fields = {"reply_checked_at": now}
        if status and status != r.get("reply_status"):
            fields.update(reply_status=status, replied_at=_ts(when) if when else now)
            if r.get("reminder_status") == SCHEDULED:
                fields["reminder_status"] = NOT_NEEDED
            if status in (BOUNCED, STOP):
                cs.add_do_not_email(r["email"], "Bounced" if status == BOUNCED else "Replied STOP")
        db.update_record(r["id"], **fields)
        key = {REPLIED: "replied", BOUNCED: "bounced", STOP: "stop"}.get(status, "no_reply")
        summary[key] += 1
    return summary


# ── Sending the one reminder ─────────────────────────────────────────────
def reminder_content(r: dict, template: dict | None, candidate: dict) -> tuple[str, str]:
    """(subject, body) of the reminder — "" body when the sector has no follow-up message."""
    from email_composer import fill_template_body
    subject = r.get("generated_subject") or ""
    if not re.match(r"(?i)^re:", subject):
        subject = "Re: " + subject
    body = r.get("reminder_body") or ""
    if not body and template and (template.get("followup_body") or "").strip():
        jd = {"company": r.get("company") or "", "recruiter_name": r.get("recruiter_name") or "",
              "job_title": r.get("job_title") or ""}
        body = fill_template_body(template["followup_body"], jd, candidate)
    return subject, body


def send_reminders(cid, record_ids, sender_fn=None, fetch=None, sleep=time.sleep, gap=REMINDER_GAP,
                   should_stop=lambda: False) -> dict:
    """Re-check replies, then send each still-unanswered reminder once, in the original thread."""
    from send_pipeline import _sent_today, limit_hit_since
    summary = {"sent": 0, "not_needed": 0, "skipped": [], "error": ""}
    c = cs.get_candidate(cid)
    gmail = (c.get("gmail_address") or "").strip()
    pw = cs.get_app_password(cid)
    if not cs.gmail_connected(c):
        summary["error"] = "Gmail is not connected."
        return summary
    if limit_hit_since(gmail):
        summary["error"] = "Gmail's daily sending limit was reached — try again tomorrow."
        return summary
    ids = [int(i) for i in record_ids]
    check = check_replies(cid, ids, fetch)  # never remind someone who has just replied
    if check["error"]:
        summary["error"] = check["error"] + " — reminders not sent (replies could not be checked)."
        return summary
    max_daily = int(load_settings().get("max_daily_emails", 50) or 50)
    remaining = max(0, max_daily - _sent_today(gmail))
    templates = {t["id"]: t for t in cs.get_templates(cid)}
    session = None
    if sender_fn is None:
        from gmail_smtp import SmtpSession
        session = SmtpSession()
        sender_fn = session.send
    try:
        first = True
        for rid in ids:
            if should_stop():
                summary["error"] = "Stopped."
                break
            r = db.get_recruiter(rid)
            if not r or r.get("candidate_id") != cid:
                continue
            if r.get("reply_status") or r.get("reminder_status") == NOT_NEEDED:
                summary["not_needed"] += 1
                continue
            if r.get("reminder_status") != SCHEDULED or r.get("followup_closed"):
                summary["skipped"].append((rid, "No reminder scheduled (or already sent — only one is allowed)"))
                continue
            subject, body = reminder_content(r, templates.get(r.get("template_id")), c)
            if not body:
                summary["skipped"].append((rid, "This sector has no Follow-up message"))
                continue
            if remaining <= 0:
                summary["skipped"].append((rid, f"Daily limit of {max_daily} emails reached"))
                continue
            if not first:
                sleep(random.uniform(*gap))
            first = False
            mid = make_msgid(domain=gmail.split("@")[-1] or "tracjet.local")
            orig = r.get("message_id") or ""
            headers = {"Message-ID": mid, "In-Reply-To": orig, "References": orig}
            try:
                ok, msg = sender_fn(gmail, pw, r["email"], subject, body, "plain", [], headers=headers)
            except Exception as e:
                ok, msg = False, str(e)[:200]
            if ok:
                db.update_record(rid, reminder_status=SENT, reminder_sent_at=_ts(_now()), reminder_message_id=mid)
                db.log_event(r["email"], r.get("company") or "", subject, "Sent", "", candidate_id=cid,
                             job_title=r.get("job_title") or "", template_name="Reminder: " + (r.get("template_name")
                                                                                               or ""),
                             sender=gmail, attachment="", recruiter_name=r.get("recruiter_name") or "",
                             record_id=rid)
                summary["sent"] += 1
                remaining -= 1
            else:
                summary["skipped"].append((rid, f"Send failed: {msg}"))
    finally:
        if session:
            session.close()
    return summary
