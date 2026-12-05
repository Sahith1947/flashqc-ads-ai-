"""Sample websites served in demo mode instead of real fetches, so the
website-reading flow can be tried without network access or real clients.
Any address on example.com resolves to one of these."""
from urllib.parse import urlsplit

DENTAL = """<html lang="en"><head><title>Sunrise Dental | Family dentist in Jakarta</title>
<meta name="description" content="Family dental clinic in South Jakarta. Check-ups, cleaning, whitening and braces, with same-week appointments.">
<meta property="og:site_name" content="Sunrise Dental">
<script type="application/ld+json">{"@type":"Dentist","name":"Sunrise Dental","telephone":"+62 21 5550 1234",
"address":{"addressLocality":"Jakarta","addressRegion":"DKI Jakarta","addressCountry":"Indonesia"}}</script></head>
<body><nav><a href="/services">Treatments</a><a href="/contact">Contact</a><a href="https://wa.me/6281200000000">WhatsApp us</a></nav>
<h1>Healthy smiles for the whole family</h1>
<img src="/images/clinic-reception.jpg" alt="Our reception"><img src="/images/dentist-with-patient.jpg" alt="Check-up">
<p>Sunrise Dental has looked after families in South Jakarta since 2012. Our dentists explain every step before treatment.</p>
<h2>Check-up and cleaning</h2><p>Scaling and polishing from Rp 350.000.</p>
<h2>Teeth whitening</h2><p>Brighter teeth in one visit.</p>
<h2>Braces and aligners</h2><p>Free orthodontic consultation for new patients this month.</p>
<h2>Children's dentistry</h2><p>Gentle care for kids from age 3.</p>
<h2>Contact us</h2><p>Open Monday to Saturday, 9am to 8pm.</p></body></html>"""

CAFE = """<html lang="en"><head><title>Kopi Corner - Specialty coffee and catering, Singapore</title>
<meta name="description" content="Neighbourhood cafe in Singapore serving specialty coffee and pastries. Office catering for 10 to 200 people.">
<script type="application/ld+json">{"@type":"CafeOrCoffeeShop","name":"Kopi Corner",
"address":{"addressLocality":"Singapore","addressCountry":"Singapore"}}</script></head>
<body><h1>Coffee worth crossing town for</h1><img src="/images/catering-box.jpg" alt="Catering box">
<h2>Office catering</h2><p>Coffee and pastry boxes for meetings. 10% off your first catering order.</p>
<h2>Our menu</h2><p>Kopi, flat whites and fresh bakes from S$4.</p>
<h2>Private events</h2><p>Book the whole cafe for up to 40 guests.</p>
<a href="mailto:hello@kopi.example.com">Email us</a></body></html>"""

GENERIC = """<html lang="en"><head><title>Example Business</title>
<meta name="description" content="A sample business used for the demo."></head>
<body><h1>We help local customers</h1><h2>Our main service</h2><p>Free consultation for new customers.</p></body></html>"""


def is_demo_host(url: str) -> bool:
    host = urlsplit(url).hostname or ""
    return host == "example.com" or host.endswith(".example.com")


async def demo_fetch(url: str) -> tuple[str, str]:
    host = urlsplit(url).hostname or ""
    path = urlsplit(url).path
    if path not in ("", "/"):
        from app.flashqc.website import FetchError
        raise FetchError("Not part of the demo site.")
    if "dental" in host or "sunrise" in host:
        return url, DENTAL
    if "kopi" in host or "cafe" in host:
        return url, CAFE
    return url, GENERIC
