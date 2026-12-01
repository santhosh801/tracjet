"""
Company-mode lead lists:  "Company Name - email1 / email2 - Sector"  (one lead per line).

Accepted line formats: dash / en-dash / em-dash, comma, pipe or tab (Excel) separated, numbered or not,
name optional.  Blank lines and headers ("===== 1. FOOD & HOSPITALITY (26) =====") are skipped; a header
sets the sector for the lines below it.

Sector → template, in order:  1. the sector text on the line   2. the section header
3. the company name against the Sector words / Sector mapping.  Nothing matches (or a tie) → Needs Review.
"""
import re

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}")
NUMBERING_RE = re.compile(r"^\s*(?:#\s*\d{1,4}|\d{1,4}\s*[.)\]:])\s*(?=\S)")  # "1. ", "25) ", "#3 "
EDGE_SEPARATORS = " \t-–—|,;/:"
NEEDS_REVIEW = "Needs Review"

# Words each sector slot understands out of the box (the "Sector mapping" box adds more)
DEFAULT_SECTOR_MAPPING = {
    1: "restaurant, hotel, resort, bakery, sweets, food, beverage, cafe, catering, hospitality, biryani, dairy, "
       "canteen, juice, coffee",
    2: "textile, garment, fabric, spinning, cotton, silk, weaving, dyeing, apparel, manufacturing, mfg, factory, "
       "industries, industrial, exports, sago, foundry, engineering works, machinery",
    3: "non-it, non it, business, services, service, healthcare, hospital, clinic, education, college, school, "
       "logistics, transport, travel, construction, mining, real estate, trading, pharmacy, retail, office, "
       "testing, consulting, engineering services",
}

# words that help split a domain into a readable name ("kestrelsrebar" → "Kestrels Rebar")
_DOMAIN_WORDS = sorted({
    "rebar", "rebars", "hotel", "hotels", "foods", "food", "textile", "textiles", "engineering", "hospital",
    "hospitals", "tech", "technology", "solutions", "industries", "exports", "services", "service", "group",
    "india", "salem", "mills", "mill", "agro", "pharma", "pharmacy", "steel", "silks", "silk", "fashions",
    "fashion", "clothing", "roadways", "express", "tours", "travels", "resort", "resorts", "sweets", "bakery",
    "coffee", "dairy", "oil", "oils", "rice", "meditech", "medical", "healthcare", "energy", "office", "eco",
    "village", "college", "systems", "global", "infra", "builders", "constructions", "traders", "trading",
    "enterprises", "exporters", "garments", "spinning", "fabrics", "harvest", "farm", "green", "field",
    "organic", "pickles", "biryani", "paradise", "gold", "palace", "holidays", "home", "homefoods",
}, key=len, reverse=True)


def keywords_for(template: dict) -> list[str]:
    """Name + Sector words + Sector mapping (defaults when the mapping was never saved)."""
    mapping = template.get("sector_mapping")
    if mapping is None:
        mapping = DEFAULT_SECTOR_MAPPING.get(template.get("slot"), "")
    raw = " , ".join([template.get("name") or "", template.get("role_category") or "", mapping or ""])
    words = set()
    for part in re.split(r"[,;/|&\n]+", raw):
        part = part.strip().lower()
        if len(part) >= 2:
            words.add(part)
    return sorted(words)


def _norm(text: str) -> str:
    return " " + re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip() + " "


def _phrase_hit(phrase: str, text_norm: str) -> bool:
    """Case-insensitive, whole-or-partial word match: "restaurant" ⊂ "Restaurants", "mfg" in "Mfg (Sago)"."""
    words = re.sub(r"[^a-z0-9]+", " ", phrase.lower()).split()
    if not words:
        return False
    # each word may carry a plural / suffix ("textile" → "textiles", "service" → "services")
    pat = r"\s".join(re.escape(w.rstrip("s")) + r"[a-z]{0,3}" for w in words)
    return re.search(r"\s" + pat + r"\s", text_norm) is not None


def match_sector(text: str, templates: list[dict]) -> dict | None:
    """The single best template for a sector text, or None (no hit / tie)."""
    if not (text or "").strip():
        return None
    norm = _norm(text)
    scores = []
    for t in templates:
        hits = [k for k in keywords_for(t) if _phrase_hit(k, norm)]
        # longer phrases ("engineering services") outweigh single words ("engineering")
        score = sum(len(k.split()) for k in hits)
        if score:
            scores.append((score, t))
    if not scores:
        return None
    scores.sort(key=lambda s: -s[0])
    if len(scores) > 1 and scores[0][0] == scores[1][0]:
        return None
    return scores[0][1]


def name_from_domain(email: str) -> str:
    label = (email or "").split("@")[-1].split(".")[0]
    parts = [p for p in re.split(r"[-_]+", label) if p]
    words = []
    for p in parts:
        p = p.lower()
        tail = []
        while p:
            w = next((w for w in _DOMAIN_WORDS if p.endswith(w) and len(p) > len(w)), None)
            if not w:
                break
            tail.insert(0, w)
            p = p[:-len(w)]
        words += ([p] if p else []) + tail
    return " ".join(w.capitalize() for w in words) or label


def _header_sector(line: str) -> str | None:
    """'===== 1. FOOD & HOSPITALITY (26) =====' → 'FOOD & HOSPITALITY'; other email-less lines → None."""
    if not re.match(r"^\s*(={2,}|-{3,}|#{1,3}\s|\*{2,})", line) and not re.search(r"={2,}\s*$", line):
        return None
    s = re.sub(r"^[\s=#*\-]+|[\s=#*\-]+$", "", line)
    s = NUMBERING_RE.sub("", s)
    s = re.sub(r"\(\s*\d+\s*\)\s*$", "", s).strip()
    return s or None


def parse_leads(text: str, templates: list[dict], known_emails=(), blocked=(), first_email_only=True) -> dict:
    """Parse a pasted list.  known_emails: already in the list / sent log; blocked: do-not-email list.
    Returns {"leads": [...], "duplicates": n, "blocked": n, "summary": {template name|Needs Review: n}}."""
    known = {e.lower() for e in known_emails}
    blocked = {e.lower() for e in blocked}
    seen, leads = set(), []
    dupes = blocked_n = 0
    header = None
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        emails = EMAIL_RE.findall(line)
        if not emails:
            h = _header_sector(line)
            if h is not None:
                header = h
            continue
        body = NUMBERING_RE.sub("", line)
        first = body.find(emails[0])
        last_email = EMAIL_RE.findall(body)[-1]
        last = body.rfind(last_email) + len(last_email)
        name = body[:first].strip(EDGE_SEPARATORS + "\t")
        sector_text = body[last:].strip(EDGE_SEPARATORS + "\t")
        name_source = "list"
        if not name:
            name, name_source = name_from_domain(emails[0]), "email_domain"
        tpl, how = match_sector(sector_text, templates), "sector"
        if tpl is None and header:
            tpl, how = match_sector(header, templates), "header"
        if tpl is None:
            tpl, how = match_sector(name, templates), "name"
        ordered = list(dict.fromkeys(e.lower() for e in emails))
        for i, email in enumerate(ordered):
            if first_email_only and i > 0:
                break
            if email in seen or email in known:
                dupes += 1
                continue
            if email in blocked:
                blocked_n += 1
                continue
            seen.add(email)
            leads.append({"company": name, "company_source": name_source, "email": email,
                          "sector_text": sector_text or (header or ""), "template": tpl,
                          "template_name": tpl["name"] if tpl else NEEDS_REVIEW,
                          "matched_by": how if tpl else "", "line": line})
    summary = {}
    for lead in leads:
        summary[lead["template_name"]] = summary.get(lead["template_name"], 0) + 1
    return {"leads": leads, "duplicates": dupes, "blocked": blocked_n, "summary": summary}


def summary_text(result: dict) -> str:
    parts = [f"{n} {name}" for name, n in result["summary"].items() if name != NEEDS_REVIEW]
    review = result["summary"].get(NEEDS_REVIEW, 0)
    text = f"{len(result['leads'])} leads: " + ", ".join(parts or ["0 matched"])
    text += f", {review} Needs Review"
    text += f", {result['duplicates']} duplicates skipped"
    if result["blocked"]:
        text += f", {result['blocked']} on the do-not-email list skipped"
    return text
