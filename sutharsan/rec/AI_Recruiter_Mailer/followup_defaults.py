"""Default follow-up messages for the 3 company sector templates (pre-filled when the box is empty)."""

_SIGNATURE = """Warm regards,
Santhosh
Chief Technology Officer
THE BRANDZSTORY | Creative & Tech, Salem
📞 +91 90255 12445 | 📸 instagram.com/thebrandzstory

If you don't want to receive emails like this, reply "STOP"."""

_WA = "https://wa.me/919025512445?text=Hello%20THE%20BRANDZSTORY%20%F0%9F%91%8B%0A"

DEFAULT_FOLLOWUPS = {
    1: """Dear [Recruiter Name],

Just a quick follow-up on my proposal for [Company].

This weekend, how many calls, orders and table bookings will be missed while your staff are busy serving?
Each one is a customer who quietly goes to another restaurant.

With our automation, [Company] can:
✅ Reply to every customer instantly on WhatsApp, 24x7
✅ Get more 5-star Google reviews automatically
✅ Bring old customers back with automatic offers

🎁 Your FREE Automation Audit slot is still reserved for [Company], but only 2 slots are left this month.
It takes just 15 minutes, and you'll see exactly where you're losing orders. No cost, no obligation.

📲 Tap to claim your slot on WhatsApp 👇
""" + _WA + "I%20saw%20your%20business%20proposal%20for%20restaurants.%0AI%20am%20interested%20in%20automation"
        "%20and%20growth%20for%20my%20restaurant.%0APlease%20share%20the%20details%20for%20the%20FREE%20audit."
        "%20%F0%9F%99%8F\n\n" + _SIGNATURE,
    2: """Dear [Recruiter Name],

Just a quick follow-up on my proposal for [Company].

How much time does your team spend every day calling buyers about orders, checking stock and chasing payments?
That time could be spent growing your business.

With our automation, [Company] can:
✅ See orders, stock and dispatch on your phone, live
✅ Get paid faster with automatic payment reminders
✅ Answer buyer enquiries 24x7, even when you're away from the factory

🎁 Your FREE Automation Audit slot is still reserved for [Company], but only 2 slots are left this month.
In 15 minutes, we'll show you which daily work can run automatically. No cost, no obligation.

📲 Tap to claim your slot on WhatsApp 👇
""" + _WA + "I%20saw%20your%20business%20proposal%20for%20textile%20and%20manufacturing%20units.%0AI%20am%20"
        "interested%20in%20automating%20my%20orders%2C%20stock%20and%20payments.%0APlease%20share%20the%20details"
        "%20for%20the%20FREE%20audit.%20%F0%9F%99%8F\n\n" + _SIGNATURE,
    3: """Dear [Recruiter Name],

Just a quick follow-up on my proposal for [Company].

Think about yesterday: how many enquiries, payment follow-ups and reminders did you or your staff handle by hand?
AI can do all of it for you automatically, without mistakes.

With our AI automation, [Company] can:
✅ Answer every enquiry instantly, even at night
✅ Collect payments faster with automatic reminders
✅ Never lose a lead, with every follow-up done automatically

🎁 Your FREE AI Automation Audit slot is still reserved for [Company], but only 2 slots are left this month.
In 15 minutes, we'll show you how many hours a week you can save. No cost, no obligation.

📲 Tap to claim your slot on WhatsApp 👇
""" + _WA + "I%20saw%20your%20business%20proposal%20on%20AI%20automation.%0AI%20am%20interested%20in%20automating"
        "%20the%20daily%20work%20in%20my%20business.%0APlease%20share%20the%20details%20for%20the%20FREE%20audit."
        "%20%F0%9F%99%8F\n\n" + _SIGNATURE,
}
