"""The guided setup: one topic per step, each saying why it matters, so a new owner ends up with a complete page.

Every step can be skipped and revisited, except a required one (the states you work in): the setup and the
editor won't go past it until it's filled in. A page is "set up" once its owner
reaches the last step and presses Finish (Page.setup_done); until then signing in resumes the setup.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Step:
    slug: str
    title: str
    heading: str
    why: str
    tips: tuple[str, ...] = ()
    fields: tuple[str, ...] = ()
    example: str = ""
    required: bool = False


@dataclass(frozen=True)
class LinkIdea:
    label: str
    why: str
    placeholder: str = ""


STEPS: tuple[Step, ...] = (
    Step(
        slug="business",
        title="Your business",
        heading="Who are you?",
        why=(
            "Your business name and trade are the first thing a customer sees. A clear trade, like "
            "“Licensed electrician” or “Roofing and gutters”, tells them in a second that they've found the right "
            "person, and it's what they'll see when they save your number."
        ),
        tips=(
            "Use the same name that's on your truck and invoices, so customers recognise you.",
            "Keep the trade short and specific: “Licensed master plumber” beats “Home services”.",
        ),
        fields=("name", "trade"),
    ),
    Step(
        slug="area",
        title="Where you work",
        heading="Where do you work?",
        why=(
            "Customers want someone local. Saying which states you work in, and the cities or counties within them, "
            "reassures nearby homeowners that you'll show up and saves you calls from people too far away. "
            "Licenses are issued state by state, so customers also look for the state before they hire."
        ),
        tips=(
            "Tick every state you take jobs in. You need at least one.",
            "Only tick states where you're allowed to work: licensed there, if your trade needs a license.",
            "Then list the cities or counties you cover, e.g. “Atlanta, Decatur and Gwinnett”. Add “and surrounding "
            "areas” if you're happy to travel a little further.",
        ),
        fields=("states", "service_area"),
        required=True,
    ),
    Step(
        slug="phone",
        title="Phone",
        heading="How should customers call you?",
        why=(
            "Most people who find you will want to call or text, not fill in a form. Your number becomes a "
            "one-tap Call button. A Text button lets them send photos of the problem, which helps you quote faster."
        ),
        tips=(
            "Use the number you actually answer for work.",
            "It's shown on your public page, so don't use a number you want to keep private.",
            "Untick the Text button if you can't reply to texts.",
        ),
        fields=("phone", "show_text"),
    ),
    Step(
        slug="email",
        title="Email",
        heading="Can customers email you?",
        why=(
            "Some customers, especially builders and property managers, prefer email for quotes, plans and photos. "
            "An Email button also gives people a way to reach you after hours without calling."
        ),
        tips=(
            "An address at your own domain (you@yourbusiness.com) looks more established than a personal one.",
            "It's shown on your page, so use an inbox you check. Skip this if you'd rather keep to phone calls.",
        ),
        fields=("email",),
    ),
    Step(
        slug="license",
        title="License and insurance",
        heading="Are you licensed and insured?",
        why=(
            "Homeowners are often told to check a contractor's license and insurance before hiring. Showing both up "
            "front saves them a step, sets you apart from unlicensed or uninsured competition, and tells them "
            "they're covered if something goes wrong on the job. Some states also require licensed contractors to "
            "show their number in advertising."
        ),
        tips=(
            "Copy the number exactly as it appears on your license.",
            "Add a photo of your license card too, so customers can see it with a tap. It's public, so cover anything "
            "private like a home address or date of birth.",
            "For insurance, list the cover customers ask about: general liability and its limit, workers' comp, "
            "bonding. The insurer's name helps too.",
            "In the Links step you can add your state's license lookup, so customers can check it themselves.",
            "Your trade doesn't need a license? Just fill in your insurance, or skip this step.",
        ),
        fields=("license", "license_photo", "insurance"),
    ),
    Step(
        slug="about",
        title="About you",
        heading="Tell customers about your work",
        why=(
            "A couple of sentences help a customer pick you over the next name on the list. Say what you "
            "specialise in and what makes you easy to work with."
        ),
        tips=(
            "Mention how long you've been in business, whether you're insured, and any guarantee you offer.",
            "Keep it short: two or three sentences read best on a phone.",
        ),
        fields=("bio",),
        example=(
            "Family-owned since 2012. Panel upgrades, EV chargers and remodel wiring. "
            "Licensed and insured, free estimates."
        ),
    ),
    Step(
        slug="links",
        title="Links",
        heading="Add your most useful links",
        why=(
            "Links let customers check you out without leaving your page. Reviews matter most: most people read "
            "reviews before they hire someone, and a link straight to yours builds trust fast."
        ),
        tips=("Put the most important link first; you can reorder them any time.",),
    ),
    Step(
        slug="look",
        title="Logo and colours",
        heading="Make it look like your business",
        why=(
            "Your logo and colours matching your truck, uniform and cards make the page feel like your business, so "
            "customers know it's really you. Every theme is high-contrast and easy to read outdoors."
        ),
        tips=(
            "Add your logo and it replaces the initials at the top of your page. A square logo on a plain "
            "background looks best in the circle.",
            "No logo yet? Skip it: your initials look clean too.",
        ),
        fields=("logo", "theme"),
    ),
    Step(
        slug="share",
        title="Share it",
        heading="Your page is ready. Now get it seen.",
        why=(
            "Your page only works if customers find it. Put the link and QR code everywhere someone might look you "
            "up, and it keeps working for you after every job."
        ),
        tips=(
            "Put the QR code on your truck, yard signs, invoices and business cards.",
            "Add your page as the website on your Google Business Profile, Facebook and Instagram.",
            "Text the link to recent customers and ask them for a review.",
            "Add it to your email signature and your voicemail greeting.",
        ),
    ),
)

STEP_SLUGS = [s.slug for s in STEPS]

LINK_IDEAS: tuple[LinkIdea, ...] = (
    LinkIdea(
        "Google reviews",
        "Usually the first thing people check. In your Google Business Profile, use “Ask for reviews” or “Read "
        "reviews” to copy the link.",
        "g.page/r/your-business/review",
    ),
    LinkIdea(
        "Photos of recent jobs",
        "Before-and-after photos sell your work for you. Link a Facebook album, Instagram or a shared photo album.",
        "instagram.com/yourbusiness",
    ),
    LinkIdea(
        "Request a quote",
        "A form or booking page catches customers who'd rather not call.",
        "yourbusiness.com/quote",
    ),
    LinkIdea(
        "Facebook page",
        "Lots of homeowners ask for recommendations in local Facebook groups.",
        "facebook.com/yourbusiness",
    ),
    LinkIdea("Website", "If you have one, link it for anyone who wants the full story.", "yourbusiness.com"),
    LinkIdea(
        "Check my license",
        "Your state's license lookup page with your record, so customers can verify you in one tap.",
        "",
    ),
)


def get(slug: str) -> Step | None:
    return next((s for s in STEPS if s.slug == slug), None)


def number(step: Step) -> int:
    return STEP_SLUGS.index(step.slug) + 1


def neighbours(step: Step) -> tuple[Step | None, Step | None]:
    i = STEP_SLUGS.index(step.slug)
    return (STEPS[i - 1] if i > 0 else None, STEPS[i + 1] if i + 1 < len(STEPS) else None)


def progress(page) -> list[dict]:
    """Each step with whether it's filled in, for the step list."""
    done = {}
    for step in STEPS:
        if step.slug == "links":
            done[step.slug] = page.links.exists()
        elif step.slug == "phone":
            done[step.slug] = bool(page.phone)
        elif step.slug == "area":
            done[step.slug] = bool(page.state_codes)
        elif step.slug in ("look", "share"):
            done[step.slug] = page.setup_done
        else:
            done[step.slug] = any(getattr(page, f) for f in step.fields)
    return [{"step": s, "number": i + 1, "done": done[s.slug]} for i, s in enumerate(STEPS)]


def missing_required(page) -> Step | None:
    """The first required step that isn't filled in yet, if any."""
    return next((i["step"] for i in progress(page) if i["step"].required and not i["done"]), None)


def resume_step(page) -> Step:
    """Where to pick up: the first step not filled in yet, else the colours (then the last step once finished)."""
    for item in progress(page):
        if not item["done"] and item["step"].slug not in ("look", "share"):
            return item["step"]
    return STEPS[-1] if page.setup_done else get("look")
