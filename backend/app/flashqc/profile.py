"""Business profile: read the website, understand the business, suggest a
first campaign. Rules always run; AI (when configured) improves the wording
and fills gaps. Everything is stored so the client can correct it and so
benchmarks can be grouped by category."""
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy.orm import Session

from app.flashqc import ai, categories
from app.flashqc.billing import service as billing
from app.flashqc.demo_sites import demo_fetch, is_demo_host
from app.flashqc.models import AdConnection, BusinessProfile, CategoryBenchmark, Workspace
from app.flashqc.website import FetchError, extract, fetch_html, read_site

# A sensible first daily budget when we have no category data yet: enough for
# a few clicks a day in most markets, small enough to be a cheap test.
STARTER_BUDGET = {"USD": 10, "EUR": 10, "GBP": 10, "SGD": 15, "AUD": 15, "CAD": 15, "MYR": 40,
                  "IDR": 150000, "INR": 800, "PHP": 500, "THB": 350, "VND": 250000, "JPY": 1500, "AED": 40}


def get_or_create(db: Session, ws_id: str) -> BusinessProfile:
    p = db.query(BusinessProfile).filter(BusinessProfile.workspace_id == ws_id).first()
    if not p:
        p = BusinessProfile(workspace_id=ws_id, services=[], audiences=[], offers=[], locations=[], keywords=[],
                            images=[], contact={}, suggestions={})
        db.add(p)
        db.flush()
    return p


def _ai_read(data: dict, rules_cat: str, is_demo: bool) -> dict | None:
    ids = ", ".join(c["id"] for c in categories.options())
    prompt = (
        "You read a small business website for an ad agency. Use only what the text says; do not invent prices, "
        "awards or claims. Return JSON with keys: name (string), category (one of: " + ids + "), "
        "summary (one plain sentence, max 200 chars), services (list, max 8, short), "
        "audiences (list of 3 short descriptions of likely customers), offers (list of offers or prices the site "
        "actually states, max 4), locations (cities/countries the business serves, max 5), "
        "keywords (8 search phrases customers would type, lowercase).\n"
        f"Our rules guessed category: {rules_cat}.\n"
        f"Site name: {data['name']}\nDescription: {data['summary']}\n"
        f"Headings: {data['headline_text']}\n---\n{data['text'][:12000]}"
    )
    return ai.json_call(prompt, is_demo)


def _default_audiences(cat: categories.Category, services: list, locations: list) -> list[str]:
    where = f" in {locations[0]}" if locations else " nearby"
    first = services[0].lower() if services else cat.label.lower()
    second = services[1].lower() if len(services) > 1 else None
    out = [f"Adults{where} looking for {first}", f"People{where} comparing {cat.label.lower()} options"]
    if second:
        out.append(f"People{where} who need {second}")
    return out


def _default_keywords(services: list, locations: list) -> list[str]:
    loc = locations[0].lower() if locations else ""
    out = []
    for s in services[:6]:
        s = s.lower()
        out.append(f"{s} {loc}".strip())
        out.append(f"{s} near me")
    return list(dict.fromkeys(out))[:10]


async def scan(db: Session, ws: Workspace, url: str | None = None, pasted_text: str | None = None) -> BusinessProfile:
    """Read the site (or text the user pasted when the site can't be read),
    then analyse. On fetch failure the profile keeps its old data and gets a
    readable error."""
    p = get_or_create(db, ws.id)
    if url:
        fetch = demo_fetch if (ws.is_demo and is_demo_host(url)) else fetch_html
        if ws.is_demo and not is_demo_host(url):
            p.website_url, p.status = url, "failed"
            p.scan_error = "Demo workspaces only read sample sites on example.com, e.g. https://sunrise-dental.example.com."
            db.commit()
            return p
        try:
            pages = await read_site(url, fetch=fetch)
        except FetchError as exc:
            p.website_url, p.status, p.scan_error = url, "failed", str(exc)
            db.commit()
            return p
        data = extract(pages)
        p.website_url = pages[0].url
    else:
        text = (pasted_text or "").strip()[:20000]
        first = text.split("\n", 1)[0][:120]
        data = {"name": p.name or first, "summary": text[:300], "services": [], "offers": [], "locations": [],
                "contact": {}, "images": [], "language": None, "headline_text": first, "text": text}

    cat_id, conf, _ = categories.classify(data["text"], data["headline_text"])
    smart = _ai_read(data, cat_id, not billing.ai_allowed(db, ws))
    source = "rules"
    if smart:
        source = "ai"
        if smart.get("category") in categories.BY_ID:
            conf = max(conf, 0.8) if smart["category"] == cat_id else 0.6
            cat_id = smart["category"]
    cat = categories.get(cat_id)

    def pick(key, limit, max_len):
        got = ai.strings(smart.get(key), limit, max_len) if smart else []
        return got or data.get(key, [])[:limit]

    p.name = (smart or {}).get("name") or data["name"] or p.name
    p.name = str(p.name)[:120] if p.name else None
    p.summary = str((smart or {}).get("summary") or data["summary"] or "")[:400]
    p.services = pick("services", 8, 60)
    p.offers = pick("offers", 4, 160)
    p.locations = pick("locations", 5, 60)
    p.audiences = (ai.strings(smart.get("audiences"), 3, 120) if smart else []) or _default_audiences(cat, p.services, p.locations)
    p.keywords = (ai.strings(smart.get("keywords"), 10, 60) if smart else []) or _default_keywords(p.services, p.locations)
    if p.category_source != "user":  # never override a category the client chose
        p.category, p.category_confidence, p.category_source = cat_id, Decimal(str(conf)), source
    p.contact = data["contact"] or p.contact or {}
    p.images = data["images"] or p.images or []
    p.language = data["language"]
    p.page_text = data["text"]
    p.analysis_source = source
    p.status, p.scan_error, p.scanned_at = "ready", None, datetime.now(timezone.utc)
    p.suggestions = suggest(db, ws, p)
    db.commit()
    return p


# ------------------------------------------------------------- suggestions

def _meta_currency(db: Session, ws_id: str) -> str | None:
    c = db.query(AdConnection).filter(AdConnection.workspace_id == ws_id, AdConnection.provider == "meta").first()
    return c.currency if c and c.currency else None


def benchmark_for(db: Session, ws: Workspace, category: str | None, provider: str, currency: str | None):
    if not category or not currency:
        return None
    return db.query(CategoryBenchmark).filter(
        CategoryBenchmark.category == category, CategoryBenchmark.provider == provider,
        CategoryBenchmark.currency == currency, CategoryBenchmark.is_demo == bool(ws.is_demo)).first()


def _round_budget(x: float, currency: str) -> float:
    if x >= 10000:
        return float(round(x, -4))
    if x >= 1000:
        return float(round(x, -2))
    return float(max(1, round(x)))


def budget_advice(db: Session, ws: Workspace, p: BusinessProfile) -> dict:
    currency = _meta_currency(db, ws.id) or "USD"
    bench = benchmark_for(db, ws, p.category, "meta", currency)
    starter = STARTER_BUDGET.get(currency, 10)
    if bench and bench.metrics.get("cpl"):
        cpl = bench.metrics["cpl"]
        # roughly one lead a day at the category's typical cost, never below the starter amount
        daily = _round_budget(max(starter, float(cpl["median"])), currency)
        weekly_low = round(daily * 7 / float(cpl["p75"]), 1) if cpl.get("p75") else None
        weekly_high = round(daily * 7 / float(cpl["p25"]), 1) if cpl.get("p25") else None
        return {"daily": daily, "currency": currency, "basis": "category",
                "why": f"Similar {categories.get(p.category).label.lower()} accounts on FlashQC pay about "
                       f"{currency} {float(cpl['median']):,.2f} per lead (middle of {bench.workspaces} accounts, last "
                       f"{bench.window_days} days). This budget aims for about one lead a day.",
                "expect": {"leads_per_week_low": weekly_low, "leads_per_week_high": weekly_high}}
    return {"daily": float(starter), "currency": currency, "basis": "starter",
            "why": "A small test budget. Once your ads have a week or two of results we'll suggest a better number.",
            "expect": None}


_DANGLING = {"for", "the", "a", "an", "with", "to", "and", "in", "of", "your", "our", "at", "on", "new", "this", "from", "by", "or"}


def _fit(text: str, limit: int) -> str:
    """Trim to a limit on a word boundary, without a dangling comma."""
    text = " ".join(text.split()).rstrip(".")
    if len(text) <= limit:
        return text
    words = text[:limit + 1].rsplit(" ", 1)[0].rstrip(",;:-").split(" ")
    while len(words) > 2 and words[-1].lower() in _DANGLING:
        words.pop()
    return " ".join(words) or text[:limit]


def _template_copy(p: BusinessProfile, cat: categories.Category) -> list[dict]:
    """Three genuinely different drafts without AI: lead with the offer, with
    the problem you solve, and with what makes you a safe choice."""
    name = p.name or "We"
    where = f" in {p.locations[0]}" if p.locations else ""
    services = [s.lower() for s in p.services[:3]] or [cat.label.lower()]
    first = services[0]
    offer = (p.offers[0].rstrip(".") if p.offers else "")
    listed = ", ".join(services[:-1]) + f" and {services[-1]}" if len(services) > 1 else services[0]
    angles = ["Lead with your offer", "Lead with what people need", "Lead with who you are"]
    drafts = [
        (offer or f"Ask about {first}",
         (f"{offer}. " if offer else "") + f"{name}{where}. Tap Sign up, leave your number and we'll call you back within a day.",
         "Reply in under a minute"),
        (f"{first.capitalize()}{where}",
         f"Looking for {first}{where}? {name} can help. Send your details and we'll answer your questions, no obligation.",
         "No obligation"),
        (f"{name}: {listed}" if len(f"{name}: {listed}") <= 40 else name,
         f"{name}{where}: {listed}. {p.summary.rstrip('.') + '.' if p.summary else ''} Tell us what you need and we'll get back to you.",
         "We reply within a day"),
    ]
    return [{"angle": angles[i], "headline": _fit(h, 40), "primary_text": _fit(t, 300) + ".", "description": _fit(d, 60)}
            for i, (h, t, d) in enumerate(drafts)]


def copy_variants(p: BusinessProfile, is_demo: bool) -> tuple[list[dict], str]:
    cat = categories.get(p.category)
    data = ai.json_call(
        "Write 3 Meta lead ad variations for this business. Plain, specific, honest; no hype words, no emoji, no "
        "claims or prices the business didn't state. Each uses a different angle from: " + "; ".join(cat.angles) + ".\n"
        'Return JSON: {"variants": [{"angle": "...", "primary_text": "<=250 chars", "headline": "<=40 chars", '
        '"description": "<=30 chars"}]}\n'
        f"Business: {p.name}\nWhat they do: {p.summary}\nServices: {', '.join(p.services)}\n"
        f"Offers they state: {'; '.join(p.offers) or 'none'}\nWhere: {', '.join(p.locations) or 'local'}", is_demo)
    out = []
    for v in (data or {}).get("variants", []) if isinstance((data or {}).get("variants"), list) else []:
        if isinstance(v, dict) and v.get("primary_text") and v.get("headline"):
            out.append({"angle": str(v.get("angle", ""))[:60], "primary_text": str(v["primary_text"])[:300],
                        "headline": str(v["headline"])[:40], "description": str(v.get("description", ""))[:60]})
    if len(out) >= 2:
        return out[:3], "ai"
    return _template_copy(p, cat), "template"


def checks(p: BusinessProfile) -> list[dict]:
    """Factual things we noticed on the site that affect ads."""
    cat = categories.get(p.category)
    out = []
    if cat.special_ad_category:
        out.append({"level": "warn", "text": f"Meta treats {cat.label.lower()} ads as a special category "
                    f"({cat.special_ad_category.title()}). We'll declare it for you; age and detailed targeting are limited."})
    if not p.offers:
        out.append({"level": "info", "text": "We didn't find a clear offer or price on your site. Ads with a concrete "
                    "reason to reply (a free consultation, a starting price) are easier to write."})
    if not (p.contact or {}).get("whatsapp") and not (p.contact or {}).get("phone"):
        out.append({"level": "info", "text": "No phone or WhatsApp link found. Leads will expect a fast reply, so "
                    "decide who calls them back."})
    if not p.images:
        out.append({"level": "info", "text": "No usable photos found on the site. You'll need an image for a Meta ad."})
    return out


def suggest(db: Session, ws: Workspace, p: BusinessProfile) -> dict:
    cat = categories.get(p.category)
    variants, copy_source = copy_variants(p, not billing.ai_allowed(db, ws))
    name_bits = [p.services[0] if p.services else cat.label, p.locations[0] if p.locations else None]
    return {
        "category_label": cat.label,
        "goal": "leads",
        "goal_why": cat.goal_hint,
        "campaign_name": " - ".join(b for b in name_bits if b)[:80] + " leads",
        "offer": (p.offers[0] if p.offers else f"Ask about {name_bits[0].lower()}")[:160],
        "locations": p.locations[:3],
        "age_min": cat.age_min,
        "special_ad_category": cat.special_ad_category,
        "form_questions": list(cat.form_questions),
        "budget": budget_advice(db, ws, p),
        "copy": variants,
        "copy_source": copy_source,
        "images": p.images[:6],
        "checks": checks(p),
    }


def out(p: BusinessProfile) -> dict:
    return {
        "website_url": p.website_url, "status": p.status, "scan_error": p.scan_error, "scanned_at": p.scanned_at,
        "name": p.name, "category": p.category, "category_label": categories.get(p.category).label if p.category else None,
        "category_confidence": float(p.category_confidence) if p.category_confidence is not None else None,
        "category_source": p.category_source, "summary": p.summary, "services": p.services or [],
        "audiences": p.audiences or [], "offers": p.offers or [], "locations": p.locations or [],
        "keywords": p.keywords or [], "images": p.images or [], "contact": p.contact or {},
        "analysis_source": p.analysis_source, "suggestions": p.suggestions or {}, "updated_at": p.updated_at,
    }
