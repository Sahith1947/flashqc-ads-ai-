"""Fill in required settings from hosting-provided env vars.

On Vercel with the Supabase integration, the platform injects POSTGRES_URL and
Supabase secrets but not this app's own DATABASE_URL / SECRET_KEY /
OAUTH_TOKEN_ENCRYPTION_KEY. Explicitly set values always win; these fallbacks
only fill gaps so nobody has to hand-copy secrets between dashboards.
"""
import base64
import hashlib
import os
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

# Query params psycopg2/libpq understands; Supabase adds others (e.g. "supa")
# that libpq rejects with "invalid connection option".
_LIBPQ_PARAMS = {"sslmode", "sslrootcert", "connect_timeout", "application_name", "options"}


def _normalise_db_url(url: str) -> str:
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    parts = urlsplit(url)
    query = [(k, v) for k, v in parse_qsl(parts.query) if k in _LIBPQ_PARAMS]
    if not any(k == "sslmode" for k, _ in query) and "supabase" in (parts.hostname or ""):
        query.append(("sslmode", "require"))
    return urlunsplit(parts._replace(query=urlencode(query)))


def _derived(label: str, master: str) -> bytes:
    return hashlib.sha256(f"flashqc:{label}:{master}".encode()).digest()


def apply_env_fallbacks() -> None:
    db_url = os.getenv("DATABASE_URL") or os.getenv("POSTGRES_URL")
    if db_url:
        os.environ["DATABASE_URL"] = _normalise_db_url(db_url)

    master = next(
        (os.getenv(k) for k in (
            "SUPABASE_JWT_SECRET",
            "SUPABASE_SECRET_KEY",
            "SUPABASE_SERVICE_ROLE_KEY",
            "POSTGRES_PASSWORD",
        ) if os.getenv(k)),
        None,
    )
    if not master:
        return
    # Derived (not reused) so a Supabase-issued JWT can never validate here.
    if not os.getenv("SECRET_KEY"):
        os.environ["SECRET_KEY"] = base64.urlsafe_b64encode(_derived("jwt", master)).decode()
    if not os.getenv("OAUTH_TOKEN_ENCRYPTION_KEY"):
        os.environ["OAUTH_TOKEN_ENCRYPTION_KEY"] = base64.urlsafe_b64encode(
            _derived("oauth-fernet", master)
        ).decode()
