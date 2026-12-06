"""Minimal Stripe client: Checkout, Customer Portal, webhook verification.
Plain HTTPS calls, so no SDK pin to maintain. The secret key stays on the
server; the browser only ever gets a Stripe-hosted URL to open."""
import hashlib
import hmac
import os
import time

import httpx

API = "https://api.stripe.com/v1"
TOLERANCE = 300


class StripeError(Exception):
    pass


def configured() -> bool:
    return bool(os.getenv("STRIPE_SECRET_KEY"))


def price_id(plan: str, interval: str) -> str | None:
    """STRIPE_PRICE_GROWTH_MONTH, STRIPE_PRICE_PRO_YEAR, ..."""
    return os.getenv(f"STRIPE_PRICE_{plan.upper()}_{interval.upper()}")


def plan_for_price(pid: str) -> tuple[str, str] | None:
    for plan in ("growth", "pro"):
        for interval in ("month", "year"):
            if pid and price_id(plan, interval) == pid:
                return plan, interval
    return None


def _flatten(data, prefix=""):
    out = []
    if isinstance(data, dict):
        for k, v in data.items():
            out += _flatten(v, f"{prefix}[{k}]" if prefix else k)
    elif isinstance(data, list):
        for i, v in enumerate(data):
            out += _flatten(v, f"{prefix}[{i}]")
    elif data is not None:
        out.append((prefix, "true" if data is True else "false" if data is False else str(data)))
    return out


async def call(method: str, path: str, data: dict | None = None, idempotency_key: str | None = None) -> dict:
    headers = {"Authorization": f"Bearer {os.environ['STRIPE_SECRET_KEY']}"}
    if idempotency_key:
        headers["Idempotency-Key"] = idempotency_key
    async with httpx.AsyncClient(timeout=20) as c:
        r = await c.request(method, f"{API}/{path}", headers=headers,
                            data=_flatten(data or {}) if method != "GET" else None,
                            params=_flatten(data or {}) if method == "GET" else None)
    body = r.json() if r.content else {}
    if r.status_code >= 400:
        raise StripeError((body.get("error") or {}).get("message") or f"Stripe error {r.status_code}")
    return body


def verify(payload: bytes, header: str, secret: str, now: float | None = None) -> bool:
    """Stripe-Signature: t=<unix>,v1=<hex hmac of "t.payload">."""
    parts = {}
    for item in (header or "").split(","):
        k, _, v = item.partition("=")
        parts.setdefault(k.strip(), []).append(v.strip())
    try:
        t = int(parts["t"][0])
    except (KeyError, ValueError):
        return False
    if abs((now or time.time()) - t) > TOLERANCE:
        return False
    expected = hmac.new(secret.encode(), f"{t}.".encode() + payload, hashlib.sha256).hexdigest()
    return any(hmac.compare_digest(expected, s) for s in parts.get("v1", []))
