import { useState } from 'react';
import { useParams, useSearchParams } from 'react-router-dom';
import { ExternalLink } from 'lucide-react';
import { api, ws } from '../api';
import { useAuth } from '../auth';
import { PLAN_NAME, day } from '../format';
import PlanCards, { IntervalToggle } from '../PlanCards';
import { useToast } from '../../context/ToastContext';
import { useLoad } from '../useLoad';
import { Button, Callout, Card, ErrorState, Loading, Modal, PageHeader, Pill, Table } from '../ui';

const usd = (v, cur = 'USD') => new Intl.NumberFormat(undefined, { style: 'currency', currency: cur }).format(v);

function Meter({ label, used, limit, note }) {
  const unlimited = limit === null || limit === undefined;
  const share = unlimited ? 0 : Math.min(1, used / Math.max(limit, 1));
  const tone = share >= 1 ? 'bg-red-600' : share >= 0.8 ? 'bg-amber-500' : 'bg-coral-600';
  return (
    <div>
      <div className="flex items-baseline justify-between gap-2 text-sm">
        <span className="text-stone-700">{label}</span>
        <span className="tabular font-medium text-stone-900">{used}{unlimited ? '' : ` of ${limit}`}{unlimited && <span className="font-normal text-stone-500"> · unlimited</span>}</span>
      </div>
      {!unlimited && (
        <div className="mt-1.5 h-2 overflow-hidden rounded-full bg-stone-100" role="progressbar" aria-label={label}
             aria-valuemin={0} aria-valuemax={limit} aria-valuenow={used}>
          <div className={`h-full rounded-full ${tone}`} style={{ width: `${share * 100}%` }} />
        </div>
      )}
      {note && <p className="mt-1 text-xs text-stone-500">{note}</p>}
    </div>
  );
}

const STATUS_TEXT = { trialing: 'Free trial', active: 'Active', past_due: 'Payment failed', canceled: 'Cancelled' };

export default function Billing() {
  const { wsId } = useParams();
  const [params, setParams] = useSearchParams();
  const { refresh } = useAuth();
  const { showSuccess, showError } = useToast();
  const { data, error, loading, reload } = useLoad(`${ws(wsId)}/billing`);
  const { data: catalog } = useLoad('/fq/plans');
  const [interval, setPeriod] = useState(params.get('interval') === 'year' ? 'year' : 'month');
  const [confirm, setConfirm] = useState(params.get('plan') && params.get('plan') !== 'free' ? params.get('plan') : null);
  const [busy, setBusy] = useState(false);
  const outcome = params.get('checkout');

  if (loading && !data) return <Loading />;
  if (error && !data) return <ErrorState message={error} onRetry={reload} />;
  const sub = data.subscription;
  const current = data.plan.id;
  const plans = catalog?.plans || [];
  const canManage = data.can_manage;

  async function choose(plan) {
    setBusy(true);
    try {
      const r = await api(`${ws(wsId)}/billing/checkout`, { method: 'POST', body: { plan, interval } });
      if (r.url) {
        window.location.assign(r.url); // Stripe's secure checkout page
        return;
      }
      showSuccess(plan === 'free' ? 'You’re on the Free plan now.' : `You’re on ${PLAN_NAME[plan]} now.`);
      setConfirm(null);
      setParams({}, { replace: true });
      reload();
      refresh();
    } catch (e) {
      showError(e.message);
    } finally {
      setBusy(false);
    }
  }

  async function portal() {
    setBusy(true);
    try {
      const r = await api(`${ws(wsId)}/billing/portal`, { method: 'POST' });
      window.location.assign(r.url);
    } catch (e) {
      showError(e.message);
      setBusy(false);
    }
  }

  const target = plans.find((p) => p.id === confirm);
  const action = (p) => {
    if (!canManage) return null;
    if (p.id === current) return { label: 'Current plan', disabled: true, variant: 'secondary' };
    // Stripe subscribers change or cancel on Stripe's portal, so card and
    // proration stay in one place.
    if (sub.source === 'stripe' && current !== 'free') return { label: 'Change in billing portal', onClick: portal, variant: 'secondary' };
    if (p.id === 'free') return { label: 'Move to Free', onClick: () => setConfirm('free'), variant: 'ghost' };
    const up = (p.id === 'pro') || current === 'free';
    const trial = p.trial_days && !sub.trial_used;
    return { label: trial ? `Start ${p.trial_days}-day free trial` : up ? `Upgrade to ${p.name}` : `Switch to ${p.name}`,
             onClick: () => setConfirm(p.id) };
  };

  return (
    <div className="mx-auto max-w-6xl">
      <PageHeader title="Plan & billing" subtitle="Your plan, what you’ve used this month, and your invoices." />

      {outcome === 'success' && <Callout tone="good" className="mb-4" title="Thanks, your payment went through.">Your new plan is active. It can take a few seconds to show here.</Callout>}
      {outcome === 'cancelled' && <Callout className="mb-4">Checkout was cancelled. Nothing was charged.</Callout>}
      {sub.status === 'past_due' && (
        <Callout tone="warn" className="mb-4" title="Your last payment didn’t go through">
          We’ll try again automatically. Update your card in the billing portal to keep your {PLAN_NAME[sub.paid_plan]} features.
        </Callout>
      )}
      {data.demo && <Callout className="mb-4">Demo: choosing a plan here changes it straight away with a pretend payment. No card is charged.</Callout>}

      <div className="grid gap-4 lg:grid-cols-3">
        <Card title="Your plan" className="lg:col-span-1">
          <p className="flex items-center gap-2">
            <span className="text-2xl font-semibold text-stone-900">{data.plan.name}</span>
            {sub.plan !== 'free' && <Pill tone={sub.status === 'past_due' ? 'warn' : sub.status === 'trialing' ? 'coral' : 'good'}>{STATUS_TEXT[sub.status] || sub.status}</Pill>}
          </p>
          <p className="mt-1 text-sm text-stone-600">
            {current === 'free' ? 'Free forever.'
              : `${usd(sub.interval === 'year' ? data.plan.yearly_usd : data.plan.monthly_usd)} a ${sub.interval === 'year' ? 'year' : 'month'}.`}
            {sub.current_period_end && current !== 'free' && (
              <> {sub.status === 'trialing' ? 'Trial ends' : sub.cancel_at_period_end ? 'Ends' : 'Renews'} {day(sub.current_period_end)}.</>
            )}
          </p>
          {canManage && sub.source === 'stripe' && (
            <Button className="mt-4" onClick={portal} disabled={busy}>
              Manage card and invoices <ExternalLink className="h-4 w-4" aria-hidden="true" />
            </Button>
          )}
          {sub.source === 'manual' && current !== 'free' && <p className="mt-3 text-xs text-stone-500">Your agency manages this plan for you.</p>}
          {!canManage && <p className="mt-3 text-xs text-stone-500">Only the owner of this business can change the plan.</p>}
        </Card>
        <Card title="This month’s usage" className="lg:col-span-2">
          <div className="grid gap-5 sm:grid-cols-3">
            <Meter label="Live campaigns" used={data.usage.live_campaigns.used} limit={data.usage.live_campaigns.limit}
                   note="Campaigns created on Meta or Google" />
            <Meter label="AI drafts" used={data.usage.ai_requests.used} limit={data.usage.ai_requests.limit}
                   note="After this, drafts use templates" />
            <Meter label="Team members" used={data.usage.seats.used} limit={data.usage.seats.limit} note="Including pending invites" />
          </div>
        </Card>
      </div>

      <div className="mb-4 mt-10 flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-stone-900">Plans</h2>
          <p className="text-sm text-stone-600">Ad spend is paid to Meta or Google directly and isn’t included.</p>
        </div>
        <IntervalToggle value={interval} onChange={setPeriod} />
      </div>
      {plans.length ? <PlanCards plans={plans} interval={interval} current={current} action={action} /> : <Loading />}

      {canManage && (
        <Card title="Invoices" className="mt-10">
          <Table rowKey={(r) => r.id} rows={data.invoices || []}
                 empty={<p className="pb-5 text-sm text-stone-600">No invoices yet.</p>}
                 columns={[
                   { key: 'date', label: 'Date', render: (r) => day(r.date) },
                   { key: 'plan', label: 'Plan', render: (r) => PLAN_NAME[r.plan] || r.plan },
                   { key: 'amount', label: 'Amount', right: true, render: (r) => usd(r.amount, r.currency) },
                   { key: 'status', label: 'Status', render: (r) => <Pill tone={r.status === 'paid' ? 'good' : 'warn'}>{r.status === 'paid' ? 'Paid' : 'Failed'}</Pill> },
                   { key: 'url', label: '', render: (r) => r.url && <a href={r.url} target="_blank" rel="noreferrer" className="text-coral-700 underline underline-offset-2">View</a> },
                 ]} />
        </Card>
      )}

      {confirm && target && (
        <Modal title={confirm === 'free' ? 'Move to the Free plan?' : `Switch to ${target.name}?`} onClose={() => { setConfirm(null); setParams({}, { replace: true }); }}>
          {confirm === 'free' ? (
            <p className="text-sm text-stone-700">You keep your data. Paid features such as Google Ads, CSV export and alerts stop working, and results older than 30 days are hidden.</p>
          ) : (
            <div className="space-y-2 text-sm text-stone-700">
              <p><strong>{usd(interval === 'year' ? target.yearly_usd : target.monthly_usd)}</strong> {interval === 'year' ? 'a year' : 'a month'}{target.trial_days && !sub.trial_used ? `, after a ${target.trial_days}-day free trial` : ''}.</p>
              <p>{data.demo ? 'Demo: this changes the plan now with a pretend payment.' : 'You’ll go to our payment provider, Stripe, to enter your card. We never see your card number.'}</p>
            </div>
          )}
          <div className="mt-6 flex justify-end gap-2">
            <Button variant="ghost" onClick={() => { setConfirm(null); setParams({}, { replace: true }); }}>Not now</Button>
            <Button variant={confirm === 'free' ? 'danger' : 'primary'} disabled={busy} onClick={() => choose(confirm)}>
              {busy ? 'Working…' : confirm === 'free' ? 'Move to Free' : data.demo ? 'Confirm' : 'Continue to payment'}
            </Button>
          </div>
        </Modal>
      )}
    </div>
  );
}
