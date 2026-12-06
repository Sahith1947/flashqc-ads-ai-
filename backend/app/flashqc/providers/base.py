"""Provider interface. Adapters return plain dicts; all maths stays in
app.flashqc.metrics."""
from dataclasses import dataclass
from datetime import date
from typing import Optional, Protocol


class ProviderError(Exception):
    """A provider call failed. ``message`` is safe to show to the client."""

    def __init__(self, message: str, *, reconnect: bool = False, retryable: bool = False):
        super().__init__(message)
        self.message = message
        self.reconnect = reconnect
        self.retryable = retryable


class ProviderNotConfigured(ProviderError):
    pass


@dataclass
class Credentials:
    access_token: Optional[str]
    refresh_token: Optional[str]
    account_id: Optional[str]
    login_customer_id: Optional[str] = None


class Provider(Protocol):
    name: str

    def oauth_url(self, state: str) -> str: ...
    async def exchange_code(self, code: str) -> dict: ...
    async def list_accounts(self, creds: Credentials) -> list[dict]: ...
    async def fetch_insights(self, creds: Credentials, since: date, until: date) -> list[dict]: ...
    async def search_locations(self, creds: Credentials, query: str, country_code: Optional[str]) -> list[dict]: ...
    async def find_campaign_by_marker(self, creds: Credentials, marker: str) -> Optional[dict]: ...
    async def create_paused_campaign(self, creds: Credentials, spec: dict, marker: str) -> dict: ...
    async def get_campaign_status(self, creds: Credentials, campaign_id: str) -> dict: ...
    async def set_campaign_status(self, creds: Credentials, campaign_id: str, active: bool) -> dict: ...
    async def set_daily_budget(self, creds: Credentials, campaign_id: str, amount: float, currency: str = "") -> dict: ...


def campaign_marker(idempotency_key: str) -> str:
    """Short tag embedded in the provider campaign name. On retry we search
    the provider for it before creating anything, so a timeout after the
    provider accepted the request can't produce a duplicate campaign."""
    return f"fq-{idempotency_key[:12]}"
