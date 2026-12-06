"""Audit trail and secret redaction."""
import logging
import re
from typing import Any, Optional

from sqlalchemy.orm import Session

from app.flashqc.models import AuditEvent

_SECRET_KEYS = re.compile(r"(token|secret|password|authorization|api[_-]?key|code|signature)", re.I)
_TOKEN_PATTERNS = [
    re.compile(r"EAA[A-Za-z0-9]{20,}"),           # Meta access tokens
    re.compile(r"ya29\.[A-Za-z0-9_\-]+"),          # Google access tokens
    re.compile(r"1//[A-Za-z0-9_\-]{20,}"),         # Google refresh tokens
    re.compile(r"(access_token|client_secret|refresh_token)=[^&\s]+"),
    re.compile(r"Bearer\s+[A-Za-z0-9._\-]+"),
]


def redact_text(text: Any) -> str:
    out = str(text)
    for pattern in _TOKEN_PATTERNS:
        out = pattern.sub(lambda m: m.group(0).split("=")[0] + "=[redacted]" if "=" in m.group(0) else "[redacted]", out)
    return out


def redact(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: ("[redacted]" if _SECRET_KEYS.search(str(k)) else redact(v)) for k, v in value.items()}
    if isinstance(value, list):
        return [redact(v) for v in value]
    if isinstance(value, str):
        return redact_text(value)
    return value


class RedactingFilter(logging.Filter):
    """Attach to root logging so provider errors that echo request URLs never
    put tokens into logs."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = redact_text(record.msg)
        if record.args:
            record.args = tuple(redact_text(a) if isinstance(a, str) else a for a in record.args)
        return True


def record(
    db: Session,
    workspace_id: str,
    action: str,
    *,
    user=None,
    actor: Optional[str] = None,
    target_type: Optional[str] = None,
    target_id: Optional[str] = None,
    provider: Optional[str] = None,
    detail: Optional[dict] = None,
) -> AuditEvent:
    event = AuditEvent(
        workspace_id=workspace_id,
        user_id=getattr(user, "id", None),
        actor=actor or getattr(user, "email", None) or "system",
        action=action,
        target_type=target_type,
        target_id=target_id,
        provider=provider,
        detail=redact(detail or {}),
    )
    db.add(event)
    return event
