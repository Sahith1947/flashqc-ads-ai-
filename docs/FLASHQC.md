# FlashQC Digi AI Ads

FlashQC Digi AI Ads is a client-facing ad dashboard for agencies. Clients connect their own Meta and
Google Ads accounts, build campaigns (created paused), and see which ads are working.

It is built on [Agentic Ads Studio](https://github.com/masgant99/nalarin-agentic-ads-studio)
(MIT, see `LICENSE`). Upstream code is kept; FlashQC lives in `backend/app/flashqc/` and
`frontend/src/flashqc/`.

## 1. What was verified in the upstream project (Dec 2026)

| Area | Status | Notes |
| --- | --- | --- |
| FastAPI app, JWT auth, roles/permissions | Works | Reused. Password login is disabled when Supabase Auth is on. |
| Backend tests | 166 of 178 pass on a fresh DB | 11 failures are upstream: 7 Google write-guard tests return 500 because "not configured" is checked before "confirm"; 3 upload tests; 1 stale bot-route assertion. Scheduler tests also need an empty DB. |
| `alembic upgrade head` on an empty DB | Was broken, fixed | `a1d2e3f4b5c6` tried to drop an index the baseline never created. |
| Fernet encryption of OAuth tokens | Works | Reused for all FlashQC tokens and CRM secrets. |
| Per-user Meta/Google/TikTok OAuth | Works, but per user | No client separation; FlashQC adds per-workspace connections. |
| Google Ads service | Partly reusable | Assumed a required developer token; Search campaign lacked ads, locations, EU political field. Rewritten in `providers/google.py`. |
| Meta OAuth | Pinned to v25.0 | FlashQC uses v27.0 (current since Nov 2026), configurable. |
| Brands, products, campaigns, generated ads | Global data | Not tenant-scoped, so not exposed to clients. |
| Optimization auto-mode scheduler | Simulated | Evaluates hard-coded dummy campaigns. FlashQC's automation replaces it for clients. |
| Gemini copy generation | Works with a key | FlashQC reuses the SDK for draft copy and explanations; falls back to templates. |
| Deprecated `google-generativeai` SDK | Conflicts | Pins protobuf<6 while Google libraries need >=6.33; both import fine with protobuf 6/7. Migrate to `google-genai` later. |

## 2. Architecture

- **Frontend**: React + Vite on Vercel. `/api/*` is rewritten to the FastAPI service so the
  browser talks to one origin (first-party OAuth cookie, no CORS).
- **API**: FastAPI (existing app) on Railway. Runs `alembic upgrade head` on start.
- **Worker**: same image as a Railway cron job, hourly: `python -m app.flashqc.worker`
  (sync every connected account, then analysis and alerts).
- **Database**: Supabase Postgres (session pooler connection string).
- **Identity**: one `users` table. With `AUTH_PROVIDER=supabase`, Supabase Auth sends invite
  and sign-in emails and the backend verifies Supabase tokens (JWKS) and links them to
  `users.external_auth_id`. Supabase sign-up alone grants nothing: a user row is only
  created for someone with a pending invite or an `AGENCY_ADMIN_EMAILS` address.
- **Ad account authorization** is a separate flow per workspace (Connections screen), owner only.

### Access control
Every workspace route depends on `workspace_member(role)` (`backend/app/flashqc/access.py`).
Non-members get 404. `tests/flashqc/test_isolation.py` enumerates every
`/api/v1/fq/workspaces/{workspace_id}/...` route and checks that another client's owner gets
404 on all of them (40 of 40 in the latest run).

Roles: **owner** connects accounts, invites, activates campaigns, approves budget increases,
changes auto-pause; **editor** builds and publishes paused campaigns, lowers budgets, syncs;
**viewer** reads. Agency admins (`agency_admin` role) act as owner in every workspace.

### Safety rules for spend
- Campaigns are always created **paused**. Meta: the campaign is PAUSED (ad set and ad are
  active inside it). Google: budget, campaign (PAUSED), locations, language, ad group,
  keywords and responsive search ad are created in **one atomic mutate**.
- Retry safety: every draft has an idempotency key; the provider campaign name carries
  `fq-<key>`. Publishing first searches the provider for that marker, so a timeout after the
  provider accepted the request can't create a duplicate. Meta creation resumes step by step.
- Activation: owner only, must type the campaign name and confirm spend, **and** on live
  accounts the server must have `FLASHQC_ALLOW_ACTIVATION=1` (off by default).
- Budget decreases apply immediately; increases create an approval request for an owner.
- Auto-pause: off by default, owner-only, needs min spend/impressions/days, healthy tracking,
  every ad in the campaign Not working, cost above the owner's multiple; server off switch
  `FLASHQC_AUTOPAUSE_DISABLED=1`. Only campaigns built in FlashQC are paused.
- Audit log (`fq_audit_events`) for publishes, activations, pauses, budget changes,
  connections, invites, membership and settings. Details are passed through a redactor;
  a logging filter strips Meta/Google tokens from logs.

### Metrics
`backend/app/flashqc/metrics.py` computes everything. Lead ads are ranked by cost per
qualified lead when a CRM is connected, otherwise cost per lead; sales by ROAS (when the
platform reports value) or cost per purchase. An ad is "Collecting data" until it passes
minimum spend, impressions and 3 results. Totals in different currencies are never added.
ROI is shown only when CRM revenue and other costs are both known. AI only rewrites the
already-computed facts into sentences.

### Website reading, business profile and insights
1. **Read the site** (`app/flashqc/website.py`). The client pastes a URL. We fetch the home page
   plus up to 3 linked pages (about, services, pricing, contact). SSRF guards: http(s) on ports
   80/443 only, DNS resolved by us and private/loopback/link-local/reserved addresses refused,
   the connection pinned to the checked IP (TLS still verified against the real host name),
   every redirect re-checked (max 4), HTML only, 1.5 MB cap per page, 10 s timeout. No website?
   The client can paste a description instead.
2. **Understand it** (`categories.py`, `profile.py`). Rules always run: page title, headings,
   schema.org JSON-LD (name, address, phone), offers and prices, WhatsApp/phone/email links,
   usable photos, and a whole-word keyword classifier over 14 business categories. When
   `GEMINI_API_KEY` is set (and the workspace isn't a demo) the model rewrites the summary,
   services, audiences and search phrases from the page text and may correct the category. It
   is told to use only what the site says. A category the client picks is never overridden.
3. **Store it** in `fq_business_profiles` (one per workspace): the fields above, the trimmed page
   text (for re-analysis) and the generated suggestions.
4. **Suggest a first Meta lead ad**: offer, locations, minimum age, lead-form questions for the
   category, daily budget, three copy drafts (AI, or three rule-based drafts with different
   angles), photos from the site, and checks (e.g. Meta special ad category for housing, credit
   and jobs, which is declared automatically and forces 18+ targeting).
5. **Category benchmarks** (`insights.py`, refreshed by the hourly worker into
   `fq_category_benchmarks`): last-30-day cost per lead, CTR and CPC per workspace, grouped by
   category, platform and currency; quartiles stored only when 3+ workspaces contribute. Demo
   and real data never mix.
6. **Insights** per workspace, all computed in code: comparison with the category (outside the
   middle half only), week-over-week cost per lead, creative fatigue (CTR down 30%+), cheapest
   and dearest country, unusual spend (3 standard deviations), CRM lead quality by campaign. AI
   only writes the short summary, from those findings.

The guided Meta flow (`/w/:id/create/meta`) uses all of this, can create the lead form on the
client's Page, and saves a draft that still goes through the paused-create and owner-activation
rules below.

### CRM and wacrm
wacrm's public API (checked Dec 2026, `docs/public-api.md` in ArnasDon/wacrm) has contacts,
conversations, messages and signed outbound webhooks (`message.received`,
`conversation.created`, `message.status_updated`). It does **not** expose deals, stages,
sale values or Click-to-WhatsApp referral data. So:
- `POST /api/v1/fq/webhooks/wacrm/{workspace_id}` verifies `X-Wacrm-Signature`
  (`t=…,v1=HMAC(secret, t.body)`, 5-minute window) and records new conversations as leads,
  without ad attribution.
- `POST /api/v1/fq/crm/{workspace_id}/events` (Bearer `fqcrm_…` key) takes `lead.created`,
  `lead.qualified`, `sale.won` from any CRM, or from a wacrm automation webhook step. If the
  event includes `meta_leadgen_id`, it attaches to the same Meta lead so a person is counted once.
- Meta Lead Ads webhook: `GET/POST /api/v1/fq/webhooks/meta` (verify token + `X-Hub-Signature-256`).

### Plans and billing
Three plans, defined in `backend/app/flashqc/billing/plans.py` (change prices there and in Stripe):

| | Free | Growth ($29/mo, $290/yr) | Pro ($79/mo, $790/yr) |
|---|---|---|---|
| Who it's for | Trying ads for the first time | Businesses advertising every month | Teams, multi-location |
| Platforms | Meta | Meta + Google | Meta + Google |
| Live campaigns | 1 | 10 | Unlimited |
| AI drafts per month | 25 | 300 | 1,500 |
| Results history | 30 days | 13 months | 13 months |
| Team members | 2 | 5 | 25 |
| CSV, CRM/WhatsApp tracking, alerts | – | Yes | Yes |
| Auto-pause (owner's rules) | – | – | Yes |
| Trial | – | 14 days, once per business | – |

Why this shape: Free lets a beginner launch one real Meta ad and see the value (website
reading, guided ad, insights), so sign-ups convert without a sales call. The first paywall
lands at the moment a business is getting results: a second campaign, Google, alerts, CSV.
Pro is for agencies' bigger clients and multi-location teams; automatic pausing is there
because it is the feature with the most direct money impact. Yearly is 2 months free.
Ad spend is never billed by us; clients pay Meta/Google on their own accounts.

Enforcement is server-side (`billing/service.py`): limits return HTTP 402 with a message
the UI turns into an upgrade prompt. AI calls that go over the monthly allowance fall back to
the rules-based drafts instead of failing. The effective plan is the subscription's plan while
it is `trialing`, `active` or `past_due` (Stripe is still retrying); anything else is Free.

Payments use Stripe Checkout and the Stripe customer portal (we never see card numbers):
- `POST /fq/workspaces/{id}/billing/checkout` (owner) returns a Stripe Checkout URL.
- `POST /fq/webhooks/stripe` verifies `Stripe-Signature` (HMAC, 5-minute window), stores each
  event id once (`fq_billing_events`) and mirrors subscription and invoice state.
- Webhook events to enable: `checkout.session.completed`, `customer.subscription.created`,
  `customer.subscription.updated`, `customer.subscription.deleted`, `invoice.paid`,
  `invoice.payment_failed`. Endpoint: `https://<vercel-domain>/api/v1/fq/webhooks/stripe`.
- In demo mode (or with no Stripe key in demo) choosing a plan changes it at once with a
  pretend payment.

Admin panel `/admin/billing` (agency admins): MRR/ARR, paying clients, trials, failed
payments, new/cancelled in 30 days, plan mix, monthly payments, and every client with
"Change plan" for clients you bill yourself (bank transfer, comped pilots). A client paying
by card is changed in Stripe, not here. Every plan change is in the audit log.

### Sign-up and Google login
With `FLASHQC_SELF_SIGNUP=1` anyone can create an account (`/signup`): Google, or an email
link (Supabase), or email + password (local auth). After sign-in they name their business
(`/welcome`), which creates one workspace they own on the Free plan, then go straight to
reading their website. Agency admins still create client workspaces and invite people.
With the flag off, it stays invite-only.

Supabase setup for Google: Authentication → Sign In / Providers → Google → enable, paste the
Google OAuth client ID and secret (create a "Web application" client in Google Cloud; its
authorized redirect URI is `https://<project>.supabase.co/auth/v1/callback`). Keep "Confirm
email" on so email sign-ups are verified; the API only creates accounts for verified emails.

## 3. Setup

### Local
```bash
cd backend && python -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt
export DATABASE_URL=postgresql://user:pass@localhost/flashqc SECRET_KEY=... OAUTH_TOKEN_ENCRYPTION_KEY=...
export FLASHQC_DEMO_MODE=1 DEMO_PASSWORD=choose-a-long-one FRONTEND_URL=http://localhost:5173
alembic upgrade head && python -m app.flashqc.seed_demo
uvicorn app.main:app --port 8000
cd ../frontend && npm ci && npm run dev
```
Demo sign-ins: `admin@agency.example.com`, `owner@sunrise.example.com`,
`viewer@sunrise.example.com`, `owner@kopi.example.com` (password = `DEMO_PASSWORD`).

### Environment variables

API and worker (Railway, both services):

| Name | Notes |
| --- | --- |
| `DATABASE_URL` | Supabase session pooler string (`postgresql://…pooler.supabase.com:5432/postgres`) |
| `SECRET_KEY`, `OAUTH_TOKEN_ENCRYPTION_KEY` | Generate fresh; never reuse dev values |
| `FRONTEND_URL`, `PUBLIC_API_URL` | Both the stable Vercel domain |
| `ALLOWED_ORIGINS` | The Vercel domain |
| `FLASHQC_DEMO_MODE` | `1` for the preview; unset for real clients |
| `FLASHQC_ALLOW_ACTIVATION` | Leave unset until you approve live spend |
| `AUTH_PROVIDER=supabase`, `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `AGENCY_ADMIN_EMAILS` | Service role key is server-only |
| `SUPABASE_JWT_SECRET` | Only for legacy HS256 Supabase projects |
| `FACEBOOK_APP_ID`, `FACEBOOK_APP_SECRET`, `FQ_META_REDIRECT_URI`, `META_WEBHOOK_VERIFY_TOKEN`, `META_API_VERSION` (default v27.0) | |
| `GOOGLE_ADS_CLIENT_ID`, `GOOGLE_ADS_CLIENT_SECRET`, `FQ_GOOGLE_REDIRECT_URI` | `GOOGLE_ADS_DEVELOPER_TOKEN` is optional since Google's Sept 2026 change |
| `GEMINI_API_KEY` | Optional: AI copy and explanations |
| `FLASHQC_SELF_SIGNUP` | `1` lets people sign up themselves (Free plan); unset = invite-only |
| `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET` | Server-only. Use test-mode keys first |
| `STRIPE_PRICE_GROWTH_MONTH`, `STRIPE_PRICE_GROWTH_YEAR`, `STRIPE_PRICE_PRO_MONTH`, `STRIPE_PRICE_PRO_YEAR` | Price ids (`price_…`) of four recurring USD prices you create in Stripe |

Frontend (Vercel): `VITE_AUTH_PROVIDER=supabase`, `VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY`
(publishable by design). Nothing else; no provider tokens in the bundle.

### OAuth callbacks (register exactly)
- Meta: `https://<vercel-domain>/api/v1/fq/oauth/meta/callback`
- Google: `https://<vercel-domain>/api/v1/fq/oauth/google/callback`
- Meta webhook (Leadgen): `https://<vercel-domain>/api/v1/fq/webhooks/meta`
- Supabase Auth redirect allow-list: `https://<vercel-domain>/**`

Use a stable domain (project or branch alias), not a per-deployment preview URL.

### Platform approvals needed before real client accounts
- **Meta**: Business-verified app with Advanced Access for `ads_management`, `ads_read`,
  `business_management`, `pages_show_list`, `pages_read_engagement`, `pages_manage_ads`,
  `pages_manage_metadata`, `leads_retrieval` (App Review), plus the Leadgen webhook.
- **Google**: since 2026-09-09 access belongs to the Google Cloud project that owns the OAuth
  client. Test level only works on test accounts; apply for Explorer/Basic in the Cloud Console's
  Google Ads API page. OAuth consent screen for the `adwords` scope must be verified for
  external users.

### Deploy
1. Supabase: create project "flashqc"; copy the session pooler URL.
2. Railway: new project "flashqc" from this repo. Service `api` with config file
   `deploy/railway-api.json`; service `worker` with `deploy/railway-worker.json`. Same env vars.
3. Vercel: new project "flashqc", root `frontend`. Replace `REPLACE_WITH_API_HOST` in
   `frontend/vercel.json` with the Railway API domain. Set the `VITE_*` variables.
4. Preview data: run `python -m app.flashqc.seed_demo` once (Railway shell) with `FLASHQC_DEMO_MODE=1`.

### Check the dashboard against the provider
After an account is connected and synced:

    cd backend && python -m app.flashqc.reconcile <workspace_id> 7

This pulls fresh totals from Meta/Google for the last 7 full days (account timezone) and
compares spend, impressions, clicks, leads, purchases and purchase value with what the
Overview shows. It writes nothing and exits 1 if any figure differs by more than 0.01.

## 4. Status (Dec 2026)

| Area | State |
|---|---|
| Sign-in, invites, roles, agency view | Works locally (local auth). Supabase Auth code path written and unit-tested; needs a Supabase project. |
| Workspace isolation | Verified by test: every workspace route returns 404 to another client's user. |
| Overview, reports, CSV, ROI | Works on demo data; totals reconcile with the demo provider. Not yet checked on a real account. |
| Meta lead ads: draft, preview, create paused, activate | Works on demo provider. Real calls need a Meta app with Advanced Access to `ads_management`, `pages_manage_ads`, `leads_retrieval`. |
| Google Search: draft, preview, create paused, activate | Works on demo provider. Real calls need a Google Cloud project approved for the Google Ads API (Explorer/Basic access). |
| Lead Ads webhook, CRM API, wacrm webhook | Works in tests with signatures. wacrm conversations arrive as leads without ad attribution; wacrm has no deals or sale values, so qualified/sale events must come from a wacrm automation step or another CRM. |
| Scheduled sync, alerts, recommendations, approvals | Works locally (`python -m app.flashqc.worker`). Auto-pause is off by default. |
| Plans, limits, billing page, admin revenue panel | Works on demo data and in tests (402 limits, webhook signature and replay, demo checkout, admin-only access). Real payments need a Stripe account and the env vars above; not yet tried against Stripe. |
| Self sign-up, Google login, onboarding | Local sign-up and onboarding work and are tested. Google needs the Supabase Google provider set up; the verified-email rule is unit-tested. |
| Website reading, profile, suggestions, guided Meta ad | Works on demo sample sites and in tests (SSRF guards tested). Real sites need outbound internet on the API host. AI parts need `GEMINI_API_KEY`; without it rule-based versions are used. |
| Category benchmarks and insights | Works on demo data (5 demo dental accounts). Real benchmarks appear once 3+ clients of a category have results. |
| Hosting | Not deployed: Vercel, Supabase and Railway projects still need to be created. |

