"""FlashQC data model: client workspaces and everything scoped to them.

Every table below carries ``workspace_id``. Backend routes reach these rows
only through ``app.flashqc.access`` dependencies, which check membership
first, so one client's rows are never returned to another client.
"""
from sqlalchemy import (
    Boolean, Column, Date, DateTime, ForeignKey, Integer, JSON, Numeric, String,
    Text, UniqueConstraint, Index,
)
from sqlalchemy.sql import func

from app.database import Base
from app.models import generate_uuid

ROLES = ("viewer", "editor", "owner")  # ordered: each role includes the previous


class Workspace(Base):
    __tablename__ = "fq_workspaces"
    id = Column(String, primary_key=True, default=generate_uuid)
    name = Column(String, nullable=False)
    is_demo = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class WorkspaceMember(Base):
    __tablename__ = "fq_workspace_members"
    __table_args__ = (UniqueConstraint("workspace_id", "user_id"),)
    id = Column(String, primary_key=True, default=generate_uuid)
    workspace_id = Column(String, ForeignKey("fq_workspaces.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    role = Column(String, nullable=False)  # owner / editor / viewer
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class WorkspaceInvite(Base):
    __tablename__ = "fq_workspace_invites"
    id = Column(String, primary_key=True, default=generate_uuid)
    workspace_id = Column(String, ForeignKey("fq_workspaces.id", ondelete="CASCADE"), nullable=False, index=True)
    email = Column(String, nullable=False, index=True)
    role = Column(String, nullable=False)
    token_hash = Column(String, nullable=False, unique=True)
    invited_by_user_id = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    accepted_at = Column(DateTime(timezone=True), nullable=True)
    revoked_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class AdConnection(Base):
    """One ad account a client authorized for a workspace. Tokens are Fernet
    encrypted (app.core.token_encryption) and never returned by the API."""
    __tablename__ = "fq_ad_connections"
    __table_args__ = (UniqueConstraint("workspace_id", "provider"),)
    id = Column(String, primary_key=True, default=generate_uuid)
    workspace_id = Column(String, ForeignKey("fq_workspaces.id", ondelete="CASCADE"), nullable=False, index=True)
    provider = Column(String, nullable=False)  # meta / google
    # needs_account -> connected -> needs_reconnect / error
    status = Column(String, nullable=False, default="needs_account")
    external_account_id = Column(String, nullable=True)
    # Google only: manager (MCC) account the client account is reached through.
    login_customer_id = Column(String, nullable=True)
    account_name = Column(String, nullable=True)
    currency = Column(String, nullable=True)
    timezone = Column(String, nullable=True)
    encrypted_access_token = Column(Text, nullable=True)
    encrypted_refresh_token = Column(Text, nullable=True)
    token_expires_at = Column(DateTime(timezone=True), nullable=True)
    authorized_by_user_id = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    page_ids = Column(JSON, nullable=False, default=list)  # Meta Pages used for lead ads
    last_sync_at = Column(DateTime(timezone=True), nullable=True)
    last_error = Column(Text, nullable=True)
    is_demo = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class DailyInsight(Base):
    """Provider-reported delivery for one ad, day and country, in the ad
    account's currency and timezone. ``level`` is 'ad' for rows that sum to
    account totals, 'campaign_country' for Google's separate geo breakdown."""
    __tablename__ = "fq_daily_insights"
    __table_args__ = (
        UniqueConstraint("connection_id", "level", "date", "campaign_id", "ad_id", "country"),
        Index("ix_fq_insights_ws_date", "workspace_id", "date"),
    )
    id = Column(String, primary_key=True, default=generate_uuid)
    workspace_id = Column(String, ForeignKey("fq_workspaces.id", ondelete="CASCADE"), nullable=False)
    connection_id = Column(String, ForeignKey("fq_ad_connections.id", ondelete="CASCADE"), nullable=False)
    provider = Column(String, nullable=False)
    level = Column(String, nullable=False, default="ad")
    date = Column(Date, nullable=False)
    campaign_id = Column(String, nullable=False)
    campaign_name = Column(String, nullable=True)
    ad_id = Column(String, nullable=False, default="")
    ad_name = Column(String, nullable=True)
    country = Column(String, nullable=False, default="")
    spend = Column(Numeric(14, 2), nullable=False, default=0)
    impressions = Column(Integer, nullable=False, default=0)
    clicks = Column(Integer, nullable=False, default=0)
    leads = Column(Numeric(12, 2), nullable=False, default=0)
    purchases = Column(Numeric(12, 2), nullable=False, default=0)
    purchase_value = Column(Numeric(14, 2), nullable=False, default=0)
    currency = Column(String, nullable=True)


class Lead(Base):
    """A person who became a lead. Stored once per workspace (dedupe_key),
    linked to the originating campaign/ad when the source tells us."""
    __tablename__ = "fq_leads"
    __table_args__ = (UniqueConstraint("workspace_id", "dedupe_key"),)
    id = Column(String, primary_key=True, default=generate_uuid)
    workspace_id = Column(String, ForeignKey("fq_workspaces.id", ondelete="CASCADE"), nullable=False, index=True)
    source = Column(String, nullable=False)  # meta_lead_ads / wacrm / crm_api
    dedupe_key = Column(String, nullable=False)
    provider = Column(String, nullable=True)
    campaign_id = Column(String, nullable=True)
    ad_id = Column(String, nullable=True)
    external_contact_id = Column(String, nullable=True)
    qualified = Column(Boolean, nullable=False, default=False)
    qualified_at = Column(DateTime(timezone=True), nullable=True)
    sale_value = Column(Numeric(14, 2), nullable=True)
    sale_currency = Column(String, nullable=True)
    sale_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class CampaignDraft(Base):
    __tablename__ = "fq_campaign_drafts"
    id = Column(String, primary_key=True, default=generate_uuid)
    workspace_id = Column(String, ForeignKey("fq_workspaces.id", ondelete="CASCADE"), nullable=False, index=True)
    provider = Column(String, nullable=False)
    created_by_user_id = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    # draft -> publishing -> paused -> active ; publish_failed
    status = Column(String, nullable=False, default="draft")
    spec = Column(JSON, nullable=False)
    idempotency_key = Column(String, nullable=False, unique=True)
    provider_campaign_id = Column(String, nullable=True)
    provider_status = Column(String, nullable=True)
    provider_error = Column(Text, nullable=True)
    published_at = Column(DateTime(timezone=True), nullable=True)
    activated_at = Column(DateTime(timezone=True), nullable=True)
    activated_by_user_id = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class AuditEvent(Base):
    """Append-only record of publishes, activations, pauses, budget changes,
    connection changes and membership changes. Details are redacted."""
    __tablename__ = "fq_audit_events"
    id = Column(String, primary_key=True, default=generate_uuid)
    workspace_id = Column(String, ForeignKey("fq_workspaces.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    actor = Column(String, nullable=False)  # user email or "automation"
    action = Column(String, nullable=False)
    target_type = Column(String, nullable=True)
    target_id = Column(String, nullable=True)
    provider = Column(String, nullable=True)
    detail = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)


class AutomationSettings(Base):
    __tablename__ = "fq_automation_settings"
    workspace_id = Column(String, ForeignKey("fq_workspaces.id", ondelete="CASCADE"), primary_key=True)
    reporting_sync_enabled = Column(Boolean, nullable=False, default=True)
    daily_budget_alert = Column(Numeric(14, 2), nullable=True)  # alert when daily spend exceeds
    auto_pause_enabled = Column(Boolean, nullable=False, default=False)  # opt-in, off by default
    min_spend = Column(Numeric(14, 2), nullable=False, default=50)
    min_impressions = Column(Integer, nullable=False, default=1000)
    min_days = Column(Integer, nullable=False, default=3)
    pause_when_cost_above_multiple = Column(Numeric(6, 2), nullable=False, default=2)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class Recommendation(Base):
    __tablename__ = "fq_recommendations"
    id = Column(String, primary_key=True, default=generate_uuid)
    workspace_id = Column(String, ForeignKey("fq_workspaces.id", ondelete="CASCADE"), nullable=False, index=True)
    kind = Column(String, nullable=False)  # budget_alert / pause_candidate / scale_candidate / tracking
    provider = Column(String, nullable=True)
    campaign_id = Column(String, nullable=True)
    ad_id = Column(String, nullable=True)
    title = Column(String, nullable=False)
    reason = Column(Text, nullable=False)
    metrics = Column(JSON, nullable=True)
    status = Column(String, nullable=False, default="open")  # open / dismissed / done
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class ApprovalRequest(Base):
    """Budget increases (and any other spend-raising change) wait here until
    a workspace owner approves them."""
    __tablename__ = "fq_approval_requests"
    id = Column(String, primary_key=True, default=generate_uuid)
    workspace_id = Column(String, ForeignKey("fq_workspaces.id", ondelete="CASCADE"), nullable=False, index=True)
    kind = Column(String, nullable=False)  # budget_increase
    provider = Column(String, nullable=False)
    campaign_id = Column(String, nullable=False)
    payload = Column(JSON, nullable=False)
    status = Column(String, nullable=False, default="pending")  # pending / approved / rejected / failed
    requested_by = Column(String, nullable=False)
    decided_by_user_id = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    decided_at = Column(DateTime(timezone=True), nullable=True)
    error = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class SyncRun(Base):
    __tablename__ = "fq_sync_runs"
    id = Column(String, primary_key=True, default=generate_uuid)
    workspace_id = Column(String, ForeignKey("fq_workspaces.id", ondelete="CASCADE"), nullable=False, index=True)
    connection_id = Column(String, ForeignKey("fq_ad_connections.id", ondelete="CASCADE"), nullable=False)
    status = Column(String, nullable=False, default="running")  # running / ok / failed
    rows = Column(Integer, nullable=False, default=0)
    error = Column(Text, nullable=True)
    started_at = Column(DateTime(timezone=True), server_default=func.now())
    finished_at = Column(DateTime(timezone=True), nullable=True)


class Integration(Base):
    """CRM hookups. ``wacrm``: the signing secret wacrm gave us for its
    outbound webhooks (encrypted). ``crm_api``: hash of the key a CRM uses
    to post qualified leads and sales to us."""
    __tablename__ = "fq_integrations"
    __table_args__ = (UniqueConstraint("workspace_id", "kind"),)
    id = Column(String, primary_key=True, default=generate_uuid)
    workspace_id = Column(String, ForeignKey("fq_workspaces.id", ondelete="CASCADE"), nullable=False)
    kind = Column(String, nullable=False)
    encrypted_secret = Column(Text, nullable=True)
    key_hash = Column(String, nullable=True, unique=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class BusinessProfile(Base):
    """What we know about the client's business, read from their website and
    corrected by them. One per workspace. Drives category benchmarks, campaign
    suggestions and copy drafts."""
    __tablename__ = "fq_business_profiles"
    id = Column(String, primary_key=True, default=generate_uuid)
    workspace_id = Column(String, ForeignKey("fq_workspaces.id", ondelete="CASCADE"), nullable=False, unique=True)
    website_url = Column(String, nullable=True)
    status = Column(String, nullable=False, default="empty")  # empty / ready / failed
    scan_error = Column(Text, nullable=True)
    scanned_at = Column(DateTime(timezone=True), nullable=True)
    name = Column(String, nullable=True)
    category = Column(String, nullable=True)
    category_confidence = Column(Numeric(4, 3), nullable=True)
    category_source = Column(String, nullable=True)  # rules / ai / user
    summary = Column(Text, nullable=True)
    services = Column(JSON, nullable=False, default=list)
    audiences = Column(JSON, nullable=False, default=list)
    offers = Column(JSON, nullable=False, default=list)
    locations = Column(JSON, nullable=False, default=list)  # place names seen on the site
    keywords = Column(JSON, nullable=False, default=list)
    images = Column(JSON, nullable=False, default=list)  # absolute https image URLs from the site
    contact = Column(JSON, nullable=False, default=dict)  # phone / whatsapp / email
    language = Column(String, nullable=True)
    page_text = Column(Text, nullable=True)  # trimmed visible text, for re-analysis
    suggestions = Column(JSON, nullable=False, default=dict)
    analysis_source = Column(String, nullable=True)  # rules / ai
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class CategoryBenchmark(Base):
    """Anonymous medians per business category, built from every workspace's
    synced results. Only written when at least MIN_WORKSPACES workspaces in a
    category share a currency, so no single client's numbers can be read back."""
    __tablename__ = "fq_category_benchmarks"
    __table_args__ = (UniqueConstraint("category", "provider", "currency", "is_demo"),)
    id = Column(String, primary_key=True, default=generate_uuid)
    is_demo = Column(Boolean, nullable=False, default=False)  # demo data never mixes with real
    category = Column(String, nullable=False)
    provider = Column(String, nullable=False)
    currency = Column(String, nullable=False)
    workspaces = Column(Integer, nullable=False)
    window_days = Column(Integer, nullable=False)
    metrics = Column(JSON, nullable=False)  # {"cpl": {"p25":..,"median":..,"p75":..}, "ctr": .., "cpc": ..}
    computed_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class Subscription(Base):
    """The plan a workspace is on. No row means Free. ``source``: stripe (paid
    through Stripe), manual (set by an agency admin, e.g. a comped account) or
    demo (simulated checkout in demo mode)."""
    __tablename__ = "fq_subscriptions"
    id = Column(String, primary_key=True, default=generate_uuid)
    workspace_id = Column(String, ForeignKey("fq_workspaces.id", ondelete="CASCADE"), nullable=False, unique=True)
    plan = Column(String, nullable=False, default="free")
    interval = Column(String, nullable=False, default="month")  # month / year
    status = Column(String, nullable=False, default="active")  # trialing / active / past_due / canceled
    source = Column(String, nullable=False, default="stripe")
    stripe_customer_id = Column(String, nullable=True, unique=True)
    stripe_subscription_id = Column(String, nullable=True, unique=True)
    current_period_end = Column(DateTime(timezone=True), nullable=True)
    cancel_at_period_end = Column(Boolean, nullable=False, default=False)
    trial_used = Column(Boolean, nullable=False, default=False)
    started_at = Column(DateTime(timezone=True), server_default=func.now())
    canceled_at = Column(DateTime(timezone=True), nullable=True)
    note = Column(Text, nullable=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class Payment(Base):
    """One invoice from the payment provider (paid or failed)."""
    __tablename__ = "fq_payments"
    id = Column(String, primary_key=True, default=generate_uuid)
    workspace_id = Column(String, ForeignKey("fq_workspaces.id", ondelete="CASCADE"), nullable=False, index=True)
    provider_invoice_id = Column(String, nullable=False, unique=True)
    number = Column(String, nullable=True)
    amount = Column(Numeric(12, 2), nullable=False)
    currency = Column(String, nullable=False)
    status = Column(String, nullable=False)  # paid / failed / refunded
    plan = Column(String, nullable=True)
    hosted_url = Column(String, nullable=True)
    paid_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class BillingEvent(Base):
    """Webhook events already processed, so a retried delivery does nothing twice."""
    __tablename__ = "fq_billing_events"
    id = Column(String, primary_key=True)  # provider's event id
    type = Column(String, nullable=False)
    received_at = Column(DateTime(timezone=True), server_default=func.now())


class AiUsage(Base):
    __tablename__ = "fq_ai_usage"
    __table_args__ = (UniqueConstraint("workspace_id", "month"),)
    id = Column(String, primary_key=True, default=generate_uuid)
    workspace_id = Column(String, ForeignKey("fq_workspaces.id", ondelete="CASCADE"), nullable=False)
    month = Column(String, nullable=False)  # YYYY-MM
    requests = Column(Integer, nullable=False, default=0)
