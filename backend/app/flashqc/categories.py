"""Business categories and what tends to work for each.

The classifier is a transparent keyword scorer: every category has weighted
terms, we count them in the page text (title and headings count triple) and
pick the best. It needs no API key, so it always gives an answer; the AI step
in ``website.py`` may refine it. The playbooks are starting points a beginner
can accept or change, not rules.

``special_ad_category``: Meta requires these campaigns to be declared and
limits their targeting. Getting it wrong gets ads rejected, so we flag it.
"""
import re
from collections import Counter
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Category:
    id: str
    label: str
    terms: dict  # term -> weight
    goal_hint: str  # why lead ads / what to ask
    form_questions: tuple
    angles: tuple  # copy angles that suit the category
    age_min: int = 18
    special_ad_category: str | None = None
    examples: tuple = field(default_factory=tuple)


CATEGORIES = [
    Category("dental", "Dental clinic", {"dental": 3, "dentist": 3, "teeth": 2, "orthodont*": 3, "braces": 2, "implant": 1,
             "whitening": 2, "scaling": 2, "gigi": 3, "root canal": 3},
             "People book check-ups and treatments; a short form with the treatment they want works well.",
             ("Full name", "Phone number", "Which treatment are you interested in?", "Preferred day"),
             ("A first check-up with no pressure", "Show the price or a clear starting price", "Same-week appointments")),
    Category("clinic", "Health clinic", {"clinic": 2, "doctor": 2, "health": 1, "medical": 2, "physio*": 3, "therapy": 1,
             "klinik": 3, "patient": 2, "treatment": 1},
             "People want to know you can see them soon and what it costs.",
             ("Full name", "Phone number", "What do you need help with?"),
             ("Book a consultation", "Qualified team", "Clear opening hours")),
    Category("beauty", "Beauty & salon", {"salon": 3, "beauty": 3, "spa": 2, "facial": 3, "hair": 2, "nail": 3,
             "lash": 3, "skincare": 2, "makeup": 2, "massage": 2, "aesthetic": 2},
             "Before-and-after visuals and a first-visit offer drive bookings.",
             ("Full name", "Phone number", "Which service?", "Preferred date"),
             ("First-visit offer", "Real results from clients", "Book in a minute")),
    Category("restaurant", "Restaurant & food", {"restaurant": 3, "menu": 2, "cafe": 3, "coffee": 2, "food": 1,
             "dine": 2, "delivery": 1, "catering": 3, "bakery": 3, "kopi": 3, "reservation": 2},
             "Catering, events and table bookings suit lead forms; walk-ins don't.",
             ("Full name", "Phone number", "Date and number of guests"),
             ("Signature dishes", "Book a table or event", "Location and hours")),
    Category("ecommerce", "Online shop", {"shop": 2, "cart": 3, "checkout": 3, "free shipping": 3, "add to cart": 3,
             "collection": 1, "sale": 1, "order now": 2, "size": 1},
             "Shops usually need sales campaigns with a tracked purchase; lead ads fit wholesale or pre-orders.",
             ("Full name", "Email", "What are you looking for?"),
             ("Best sellers", "Shipping and returns", "Limited offer")),
    Category("education", "Education & courses", {"course": 3, "class": 2, "school": 2, "tutor": 3, "training": 2,
             "learn": 1, "enrol": 3, "enroll": 3, "student": 2, "kursus": 3, "bootcamp": 3},
             "Parents and students compare options; ask for the course and a good time to call.",
             ("Full name", "Phone number", "Which course?", "Best time to call"),
             ("Free trial class", "Outcomes of past students", "Schedule and fees")),
    Category("real_estate", "Property & real estate", {"property": 3, "apartment": 3, "real estate": 3, "rent": 1,
             "house": 2, "villa": 2, "condo": 3, "listing": 2, "developer": 1, "rumah": 3, "bedroom": 2},
             "Housing ads must be declared to Meta, which limits age and location targeting.",
             ("Full name", "Phone number", "Budget range", "Buying or renting?"),
             ("Site visit", "Price and location", "Payment plans"),
             special_ad_category="HOUSING"),
    Category("finance", "Loans & finance", {"loan": 3, "credit": 3, "insurance": 2, "mortgage": 3, "financing": 3,
             "invest*": 2, "pinjaman": 3, "interest rate": 3},
             "Credit and loan ads must be declared to Meta (Credit category), which limits targeting.",
             ("Full name", "Phone number", "How much do you need?"),
             ("Clear terms", "Fast approval steps", "Licensed provider"),
             special_ad_category="CREDIT"),
    Category("jobs", "Hiring & recruitment", {"hiring": 3, "vacancy": 3, "career": 2, "job": 2, "recruit*": 3,
             "apply now": 2, "lowongan": 3},
             "Job ads must be declared to Meta (Employment category).",
             ("Full name", "Phone number", "Which role?", "Years of experience"),
             ("Role and pay", "Location", "How to apply"),
             special_ad_category="EMPLOYMENT"),
    Category("home_services", "Home services", {"plumb*": 3, "repair": 2, "cleaning": 3, "renovation": 3, "electric*": 2,
             "aircon": 3, "air conditioning": 3, "pest": 3, "install*": 1, "service area": 2, "contractor": 3},
             "People need help soon; ask what's wrong and where they are.",
             ("Full name", "Phone number", "What needs fixing?", "Your area"),
             ("Fast response", "Fixed, upfront prices", "Areas you cover")),
    Category("automotive", "Cars & automotive", {"car": 2, "auto": 1, "workshop": 2, "dealer": 3, "vehicle": 3,
             "test drive": 3, "motor": 2, "bengkel": 3, "service your": 2},
             "Test drives and service bookings suit lead forms.",
             ("Full name", "Phone number", "Which model or service?"),
             ("Book a test drive", "Service packages", "Trade-in offer")),
    Category("fitness", "Gym & fitness", {"gym": 3, "fitness": 3, "yoga": 3, "pilates": 3, "personal trainer": 3,
             "workout": 2, "membership": 2, "crossfit": 3},
             "A free trial session is the usual first step.",
             ("Full name", "Phone number", "What's your goal?"),
             ("Free trial session", "Coaches and classes", "Membership prices")),
    Category("travel", "Travel & hotels", {"hotel": 3, "travel": 3, "tour": 3, "resort": 3, "booking": 1, "trip": 2,
             "holiday": 2, "umrah": 3, "visa": 2},
             "Packages with dates and prices get the best enquiries.",
             ("Full name", "Phone number", "Travel dates", "Number of people"),
             ("Package and price", "Dates available", "What's included")),
    Category("b2b", "Business services & software", {"software": 3, "saas": 3, "platform": 1, "solution": 1,
             "enterprise": 3, "consulting": 3, "agency": 2, "b2b": 3, "demo": 2, "integration": 2, "pricing": 1},
             "Ask for company size and role so sales can qualify fast.",
             ("Full name", "Work email", "Company name", "Company size"),
             ("Book a demo", "Problem you solve", "Customer results"),
             age_min=21),
]
BY_ID = {c.id: c for c in CATEGORIES}
OTHER = Category("other", "Other", {}, "Start with a simple lead form and a clear offer.",
                 ("Full name", "Phone number", "How can we help?"), ("Clear offer", "Why choose you", "Easy next step"))
BY_ID["other"] = OTHER


def get(cat_id: str | None) -> Category:
    return BY_ID.get(cat_id or "other", OTHER)


def options() -> list[dict]:
    return [{"id": c.id, "label": c.label, "special_ad_category": c.special_ad_category} for c in [*CATEGORIES, OTHER]]


def _rx(term: str) -> re.Pattern:
    # whole word with an optional plural; a trailing * means "starts with"
    if term.endswith("*"):
        return re.compile(r"\b" + re.escape(term[:-1]))
    return re.compile(r"\b" + re.escape(term) + r"(?:s|es)?\b")


_PATTERNS = {c.id: [(t.rstrip("*"), w, _rx(t)) for t, w in c.terms.items()] for c in CATEGORIES}


def classify(text: str, headline_text: str = "") -> tuple[str, float, list[str]]:
    """Return (category id, confidence 0-1, matched terms). Terms match as a
    whole word (plurals allowed), so "car" doesn't fire on "care"; terms marked
    with * match as prefixes ("orthodont*" fires on "orthodontist")."""
    body = re.sub(r"\s+", " ", text.lower())
    head = re.sub(r"\s+", " ", headline_text.lower())
    scores: Counter = Counter()
    hits: dict[str, list[str]] = {}
    for c in CATEGORIES:
        for term, w, rx in _PATTERNS[c.id]:
            n = len(rx.findall(body)) + 3 * len(rx.findall(head))
            if n:
                scores[c.id] += w * min(n, 6)  # cap so one repeated word can't dominate
                hits.setdefault(c.id, []).append(term)
    if not scores:
        return "other", 0.0, []
    (best, s1), *rest = scores.most_common(2) + [("", 0)]
    s2 = rest[0][1]
    confidence = round(min(1.0, (s1 - s2) / s1 * min(1.0, s1 / 12)), 3)
    return best, confidence, hits.get(best, [])
