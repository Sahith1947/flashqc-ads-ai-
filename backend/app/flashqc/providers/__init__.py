import os

from app.flashqc.providers.base import Credentials, ProviderError, ProviderNotConfigured, campaign_marker  # noqa: F401
from app.flashqc.providers.demo import DemoProvider

PROVIDERS = ("meta", "google")


def demo_mode() -> bool:
    """FLASHQC_DEMO_MODE=1 makes every workspace use simulated providers.
    Preview deployments run this way so no real account is ever touched."""
    return os.getenv("FLASHQC_DEMO_MODE", "0") == "1"


def get_provider(name: str, demo: bool = False):
    if name not in PROVIDERS:
        raise ValueError(name)
    if demo or demo_mode():
        return DemoProvider(name)
    if name == "meta":
        from app.flashqc.providers.meta import MetaProvider
        return MetaProvider()
    from app.flashqc.providers.google import GoogleProvider
    return GoogleProvider()
