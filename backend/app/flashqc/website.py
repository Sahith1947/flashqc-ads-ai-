"""Read a client's website and turn it into a business profile.

Fetching is the risky part: the URL comes from a user and the request comes
from our server. So we only fetch http(s) on ports 80/443, resolve the host
ourselves and refuse private, loopback, link-local and reserved addresses,
connect to the address we checked (so DNS can't change between check and
connect), follow at most 4 redirects re-checking each, accept only HTML and
read at most 1.5 MB per page. We read the home page plus up to 3 same-site
pages that look useful (about, services, pricing, contact).
"""
import asyncio
import ipaddress
import json
import re
import socket
from dataclasses import dataclass, field
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit, urlunsplit

import httpx

MAX_BYTES = 1_500_000
MAX_PAGES = 4
TIMEOUT = 10.0
USER_AGENT = "FlashQC-SiteReader/1.0 (reads public pages to suggest ad settings)"
USEFUL_LINK = re.compile(r"about|service|treatment|product|pricing|price|menu|course|contact|tentang|layanan|harga", re.I)


class FetchError(Exception):
    """Shown to the user as-is, so keep messages plain."""


# ---------------------------------------------------------------- fetching

def normalise_url(raw: str) -> str:
    raw = raw.strip()
    if not re.match(r"^[a-z][a-z0-9+.-]*://", raw, re.I):
        raw = "https://" + raw
    parts = urlsplit(raw)
    if parts.scheme not in ("http", "https"):
        raise FetchError("Use a web address that starts with http:// or https://.")
    if not parts.hostname or "." not in parts.hostname:
        raise FetchError("That doesn't look like a website address.")
    if parts.username or parts.password:
        raise FetchError("Remove the username or password from the address.")
    if parts.port not in (None, 80, 443):
        raise FetchError("Only standard web ports are supported.")
    return urlunsplit((parts.scheme, parts.netloc.lower(), parts.path or "/", parts.query, ""))


def _public_ip(host: str, port: int) -> str:
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror:
        raise FetchError("We couldn't find that website. Check the address.")
    addrs = {i[4][0] for i in infos}
    for a in addrs:
        ip = ipaddress.ip_address(a.split("%")[0])
        if not ip.is_global or ip.is_multicast:
            raise FetchError("That address points to a private network, so we can't read it.")
    return sorted(addrs)[0]


async def _get_once(client: httpx.AsyncClient, url: str) -> httpx.Response:
    parts = urlsplit(url)
    port = parts.port or (443 if parts.scheme == "https" else 80)
    ip = await asyncio.to_thread(_public_ip, parts.hostname, port)
    host_for_url = f"[{ip}]" if ":" in ip else ip
    pinned = urlunsplit((parts.scheme, f"{host_for_url}:{port}", parts.path or "/", parts.query, ""))
    req = client.build_request("GET", pinned, headers={"Host": parts.netloc},
                               extensions={"sni_hostname": parts.hostname})
    resp = await client.send(req, stream=True)
    try:
        if resp.is_redirect:
            return resp
        ctype = resp.headers.get("content-type", "")
        if resp.status_code >= 400:
            raise FetchError(f"The website answered with an error ({resp.status_code}).")
        if "html" not in ctype:
            raise FetchError("That address isn't a web page.")
        body = bytearray()
        async for chunk in resp.aiter_bytes():
            body += chunk
            if len(body) > MAX_BYTES:
                break
        resp._content = bytes(body[:MAX_BYTES])
        return resp
    finally:
        await resp.aclose()


async def fetch_html(url: str, client: httpx.AsyncClient | None = None) -> tuple[str, str]:
    """Return (final url, html)."""
    own = client is None
    client = client or httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=False, trust_env=False,
                                         headers={"User-Agent": USER_AGENT, "Accept": "text/html"})
    try:
        for _ in range(5):
            try:
                resp = await _get_once(client, url)
            except httpx.TimeoutException:
                raise FetchError("The website took too long to answer.")
            except httpx.HTTPError:
                raise FetchError("We couldn't connect to that website.")
            if resp.is_redirect:
                url = normalise_url(urljoin(url, resp.headers.get("location", "")))
                continue
            return url, resp.content.decode(resp.encoding or "utf-8", errors="replace")
        raise FetchError("The website redirected too many times.")
    finally:
        if own:
            await client.aclose()


# --------------------------------------------------------------- extraction

SKIP_TAGS = {"script", "style", "noscript", "svg", "template", "iframe", "head"}
BLOCK_TAGS = {"p", "div", "li", "section", "article", "br", "tr", "h1", "h2", "h3", "h4", "header", "footer", "td"}


@dataclass
class Page:
    url: str
    title: str = ""
    description: str = ""
    lang: str = ""
    og: dict = field(default_factory=dict)
    headings: list = field(default_factory=list)  # (level, text)
    text: str = ""
    links: list = field(default_factory=list)  # (href, text)
    images: list = field(default_factory=list)  # (src, alt)
    jsonld: list = field(default_factory=list)


class _Parser(HTMLParser):
    def __init__(self, page: Page):
        super().__init__(convert_charrefs=True)
        self.p = page
        self.skip = 0
        self.stack: list[str] = []
        self.buf: list[str] = []
        self.cur_heading: list[str] | None = None
        self.cur_link: list | None = None
        self.in_title = False
        self.in_ld = False
        self.ld_buf: list[str] = []

    def handle_starttag(self, tag, attrs):
        a = {k: (v or "") for k, v in attrs}
        if tag == "html" and a.get("lang"):
            self.p.lang = a["lang"][:12]
        if tag == "meta":
            name = (a.get("name") or a.get("property") or "").lower()
            if name == "description":
                self.p.description = a.get("content", "")[:500]
            elif name.startswith("og:"):
                self.p.og[name[3:]] = a.get("content", "")[:500]
        if tag == "title":
            self.in_title = True
        if tag == "script" and "ld+json" in a.get("type", ""):
            self.in_ld, self.ld_buf = True, []
        if tag in SKIP_TAGS and tag != "head":
            self.skip += 1
        if self.skip:
            return
        if tag in BLOCK_TAGS:
            self.buf.append("\n")
        if tag in ("h1", "h2", "h3"):
            self.cur_heading = [tag]
        if tag == "a" and a.get("href"):
            self.cur_link = [a["href"], []]
        if tag == "img":
            src = a.get("src") or a.get("data-src") or ""
            if src:
                self.p.images.append((src, a.get("alt", "")[:120]))

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False
        if tag == "script" and self.in_ld:
            self.in_ld = False
            try:
                self.p.jsonld.append(json.loads("".join(self.ld_buf)))
            except ValueError:
                pass
        if tag in SKIP_TAGS and tag != "head":
            self.skip = max(0, self.skip - 1)
            return
        if self.skip:
            return
        if tag in ("h1", "h2", "h3") and self.cur_heading:
            text = " ".join("".join(self.cur_heading[1:]).split())
            if text:
                self.p.headings.append((int(tag[1]), text[:120]))
            self.cur_heading = None
        if tag == "a" and self.cur_link:
            self.p.links.append((self.cur_link[0], " ".join("".join(self.cur_link[1]).split())[:80]))
            self.cur_link = None
        if tag in BLOCK_TAGS:
            self.buf.append("\n")

    def handle_data(self, data):
        if self.in_ld:
            self.ld_buf.append(data)
            return
        if self.in_title:
            self.p.title += data
            return
        if self.skip:
            return
        self.buf.append(data)
        if self.cur_heading is not None:
            self.cur_heading.append(data)
        if self.cur_link is not None:
            self.cur_link[1].append(data)


def parse(url: str, html: str) -> Page:
    page = Page(url=url)
    parser = _Parser(page)
    try:
        parser.feed(html)
        parser.close()
    except Exception:  # noqa: BLE001 - broken HTML still gives partial text
        pass
    lines = [" ".join(line.split()) for line in "".join(parser.buf).split("\n")]
    page.text = "\n".join(line for line in lines if line)[:40000]
    page.title = " ".join(page.title.split())[:200]
    return page


def _ld_items(data) -> list[dict]:
    if isinstance(data, list):
        return [x for d in data for x in _ld_items(d)]
    if isinstance(data, dict):
        return [data] + _ld_items(data.get("@graph", []))
    return []


GENERIC_HEADINGS = re.compile(r"^(?:our |the )?(home|services|products|pricing|prices|location|about( us)?|contact( us)?|menu|faq|blog|news|login|sign in|search|cart|"
                              r"follow us|our team|testimonials?|reviews?|gallery|get in touch|privacy|terms)$", re.I)
OFFER_WORDS = re.compile(r"\b(free|% ?off|discount|promo|offer|save|diskon|gratis|special price|starting at|from \$|"
                         r"only|limited|trial|consultation)\b", re.I)
PRICE = re.compile(r"(?:Rp\.?|IDR|USD|US\$|S\$|SGD|RM|MYR|₹|INR|€|£|\$)\s?\d[\d.,]*(?:\s?(?:k|rb|jt|juta))?", re.I)


def extract(pages: list[Page]) -> dict:
    """Rules-only reading of the pages. Always returns something usable."""
    home = pages[0]
    all_text = "\n".join(p.text for p in pages)
    ld = [i for p in pages for d in p.jsonld for i in _ld_items(d)]
    org = next((i for i in ld if isinstance(i.get("@type"), str) and re.search(
        r"Organization|Business|Store|Clinic|Dentist|Restaurant|Service|School|Hotel|Physician|Salon", i["@type"])), {})

    title_name = re.split(r"\s+[|\-–—:]\s+", home.title)[0] if home.title else ""
    name = (home.og.get("site_name") or org.get("name") or title_name or urlsplit(home.url).hostname or "").strip()[:120]

    summary = home.description or home.og.get("description") or ""
    if not summary:
        summary = next((line for line in home.text.split("\n") if len(line) > 60), "")[:300]

    services = []
    for p in pages:
        for level, h in p.headings:
            if level >= 2 and 3 <= len(h) <= 60 and len(h.split()) <= 7 and not GENERIC_HEADINGS.match(h.strip()):
                services.append(h.strip().rstrip(":"))
    services = list(dict.fromkeys(services))[:10]

    offers = []
    for line in all_text.split("\n"):
        for sent in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9])", line):
            if 12 <= len(sent) <= 160 and (OFFER_WORDS.search(sent) or PRICE.search(sent)):
                offers.append(sent)
    # concrete reasons to reply ("free…", "20% off") before plain prices
    strong = re.compile(r"\b(free|gratis|% ?off|discount|diskon|trial)\b", re.I)
    offers = sorted(dict.fromkeys(offers), key=lambda o: 0 if strong.search(o) else 1)[:6]

    locations = []
    for i in [org] + ld:
        addr = i.get("address") if isinstance(i, dict) else None
        for a in addr if isinstance(addr, list) else [addr]:
            if isinstance(a, dict):
                for k in ("addressLocality", "addressRegion", "addressCountry"):
                    v = a.get(k)
                    if isinstance(v, dict):
                        v = v.get("name")
                    if isinstance(v, str) and v.strip():
                        locations.append(v.strip())
        area = i.get("areaServed") if isinstance(i, dict) else None
        for a in area if isinstance(area, list) else [area]:
            v = a.get("name") if isinstance(a, dict) else a
            if isinstance(v, str) and v.strip():
                locations.append(v.strip())
    locations = list(dict.fromkeys(locations))[:6]

    contact: dict = {}
    for p in pages:
        for href, _ in p.links:
            h = href.strip()
            if h.startswith("tel:") and "phone" not in contact:
                contact["phone"] = h[4:][:30]
            elif re.match(r"https?://(wa\.me|api\.whatsapp\.com|wa\.link)", h) and "whatsapp" not in contact:
                contact["whatsapp"] = h[:200]
            elif h.startswith("mailto:") and "email" not in contact:
                contact["email"] = h[7:].split("?")[0][:120]
    if org.get("telephone") and "phone" not in contact:
        contact["phone"] = str(org["telephone"])[:30]

    images = []
    if home.og.get("image"):
        images.append(urljoin(home.url, home.og["image"]))
    for p in pages:
        for src, alt in p.images:
            if re.search(r"logo|icon|sprite|avatar|pixel|spacer|\.svg|\.gif", src, re.I) or src.startswith("data:"):
                continue
            images.append(urljoin(p.url, src))
    images = [i for i in dict.fromkeys(images) if i.startswith("https://")][:12]

    headline_text = " ".join([home.title, home.og.get("title", ""), *[h for _, h in home.headings[:6]]])
    return {"name": name, "summary": " ".join(summary.split())[:400], "services": services, "offers": offers,
            "locations": locations, "contact": contact, "images": images, "language": home.lang or None,
            "headline_text": headline_text, "text": all_text[:20000]}


def useful_links(page: Page) -> list[str]:
    host = urlsplit(page.url).hostname
    out = []
    for href, text in page.links:
        u = urljoin(page.url, href).split("#")[0]
        if urlsplit(u).hostname == host and urlsplit(u).scheme in ("http", "https") and u.rstrip("/") != page.url.rstrip("/"):
            if USEFUL_LINK.search(u) or USEFUL_LINK.search(text):
                out.append(u)
    return list(dict.fromkeys(out))[: MAX_PAGES - 1]


async def read_site(url: str, fetch=fetch_html) -> list[Page]:
    """Fetch the home page and a few useful pages. ``fetch`` is swappable for
    tests and demo mode."""
    url = normalise_url(url)
    final, html = await fetch(url)
    pages = [parse(final, html)]
    for link in useful_links(pages[0]):
        try:
            u, h = await fetch(normalise_url(link))
            pages.append(parse(u, h))
        except FetchError:
            continue
    return pages
