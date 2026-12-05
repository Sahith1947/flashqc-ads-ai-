import { useState } from 'react';
import { Link, Navigate } from 'react-router-dom';
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { api } from '../api';
import { useAuth } from '../auth';
import { PLAN_NAME, day } from '../format';
import { useToast } from '../../context/ToastContext';
import { useLoad } from '../useLoad';
import { Button, Callout, Card, ErrorState, Field, Loading, Modal, PageHeader, Pill, Stat, Table, inputClass } from '../ui';

const usd = (v, cur = 'USD') => (v === null || v === undefined ? '—'
  : new Intl.NumberFormat(undefined, { style: 'currency', currency: cur, maximumFractionDigits: v % 1 ? 2 : 0 }).format(v));
const monthLabel = (m) => new Date(`${m}-01T00:00:00`).toLocaleDateString(undefined, { month: 'short', year: '2-digit' });
const STATUS = { trialing: ['Trial', 'coral'], active: ['Active', 'good'], past_due: ['Payment failed', 'warn'], canceled: ['Cancelled', 'neutral'] };
const SOURCE = { stripe: 'Card (Stripe)', manual: 'Set by agency', demo: 'Demo' };

function RevenueChart({ rows, currency }) {
  const [table, setTable] = useState(false);
  const total = rows.reduce((s, r) => s + (r[currency] || 0), 0);
  return (
    <figure>
      <figcaption className="mb-2 flex items-baseline justify-between gap-2">
        <span className="text-sm text-stone-600">Payments received per month ({currency}) · {usd(total, currency)} in 6 months</span>
        <button type="button" className="text-xs text-stone-500 underline underline-offset-2 hover:text-stone-800"
                onClick={() => setTable((t) => !t)}>{table ? 'Show chart' : 'Show as table'}</button>
      </figcaption>
      {table ? (
        <table className="w-full text-sm">
          <thead><tr className="text-left text-xs text-stone-500"><th className="py-1.5 font-medium">Month</th><th className="py-1.5 text-right font-medium">Received</th></tr></thead>
          <tbody>{rows.map((r) => (
            <tr key={r.month} className="border-t border-stone-100"><td className="py-1.5">{monthLabel(r.month)}</td><td className="tabular py-1.5 text-right">{usd(r[currency] || 0, currency)}</td></tr>
          ))}</tbody>
        </table>
      ) : (
        <div className="h-56" role="img" aria-label={`Payments received per month, total ${usd(total, currency)}`}>
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={rows} margin={{ top: 4, right: 0, bottom: 0, left: 0 }}>
              <CartesianGrid vertical={false} stroke="#e7e5e4" />
              <XAxis dataKey="month" tickFormatter={monthLabel} tick={{ fontSize: 12, fill: '#78716c' }} tickLine={false} axisLine={{ stroke: '#d6d3d1' }} />
              <YAxis width={52} tick={{ fontSize: 12, fill: '#78716c' }} tickLine={false} axisLine={false} tickFormatter={(v) => `$${v}`} allowDecimals={false} />
              <Tooltip cursor={{ fill: '#f5f5f4' }} content={({ active, payload, label }) => (active && payload?.length ? (
                <div className="rounded-lg border border-stone-200 bg-white px-3 py-2 text-xs shadow-lift">
                  <p className="text-stone-500">{monthLabel(label)}</p>
                  <p className="tabular mt-0.5 font-medium text-stone-900">{usd(payload[0].value, currency)}</p>
                </div>) : null)} />
              <Bar dataKey={currency} fill="#c4452d" radius={[4, 4, 0, 0]} maxBarSize={44} isAnimationActive={false} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}
    </figure>
  );
}

function PlanMix({ rows, total }) {
  const shade = { free: 'bg-stone-300', growth: 'bg-coral-400', pro: 'bg-coral-700' };
  return (
    <div>
      <div className="flex h-3 overflow-hidden rounded-full bg-stone-100" aria-hidden="true">
        {rows.map((r) => r.clients > 0 && <div key={r.plan} className={shade[r.plan]} style={{ width: `${(r.clients / Math.max(total, 1)) * 100}%` }} />)}
      </div>
      <ul className="mt-4 space-y-2">
        {rows.map((r) => (
          <li key={r.plan} className="flex items-center justify-between text-sm">
            <span className="flex items-center gap-2 text-stone-700"><span className={`h-2.5 w-2.5 rounded-sm ${shade[r.plan]}`} />{r.name}</span>
            <span className="tabular font-medium text-stone-900">{r.clients} <span className="font-normal text-stone-500">· {total ? Math.round((r.clients / total) * 100) : 0}%</span></span>
          </li>
        ))}
      </ul>
    </div>
  );
}

export default function AdminBilling() {
  const { me } = useAuth();
  const { showSuccess, showError } = useToast();
  const { data, error, loading, reload } = useLoad(me.is_agency_admin ? '/fq/admin/billing' : null);
  const [edit, setEdit] = useState(null);
  const [plan, setPlan] = useState('free');
  const [note, setNote] = useState('');
  const [filter, setFilter] = useState('all');
  const [q, setQ] = useState('');
  const [shown, setShown] = useState(25);
  if (!me.is_agency_admin) return <Navigate to="/" replace />;
  if (loading && !data) return <Loading />;
  if (error && !data) return <ErrorState message={error} onRetry={reload} />;
  const t = data.totals;

  async function save() {
    try {
      await api(`/fq/admin/workspaces/${edit.workspace_id}/plan`, { method: 'POST', body: { plan, note } });
      showSuccess(`${edit.name} is on ${PLAN_NAME[plan]} now.`);
      setEdit(null);
      reload();
    } catch (e) {
      showError(e.message);
    }
  }

  const needle = q.trim().toLowerCase();
  const clients = data.clients
    .filter((c) => filter === 'all' || (filter === 'attention' ? c.status === 'past_due' || c.cancel_at_period_end : c.plan === filter))
    .filter((c) => !needle || c.name.toLowerCase().includes(needle) || (c.owner || '').toLowerCase().includes(needle));
  const failed = data.payments.filter((p) => p.status === 'failed');
  return (
    <div className="mx-auto max-w-6xl">
      <PageHeader eyebrow="Agency" title="Billing & revenue" subtitle="What clients pay you for the software, by plan. Ad spend isn’t included." />
      {data.demo && <Callout className="mb-4">Demo data: these clients, plans and payments are made up.</Callout>}
      {failed.length > 0 && (
        <Callout tone="warn" className="mb-4" title={`${failed.length} failed payment${failed.length > 1 ? 's' : ''}`}>
          Stripe retries automatically. Ask the client to update their card if it keeps failing.
        </Callout>
      )}

      <dl className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat label="Monthly recurring revenue" value={usd(t.mrr)} note={`${usd(t.arr)} a year`} />
        <Stat label="Paying clients" value={t.paying} note={t.arpa ? `${usd(t.arpa)} average a month` : `of ${t.clients} clients`} />
        <Stat label="On free trial" value={t.trialing} note="Growth trial, 14 days" />
        <Stat label="Last 30 days" value={`+${t.new_paid_30d} / −${t.churned_30d}`} note="New paying / cancelled" />
      </dl>

      <div className="mt-4 grid gap-4 lg:grid-cols-3">
        <Card title="Revenue" className="lg:col-span-2">
          {data.revenue_currencies.map((c) => <RevenueChart key={c} rows={data.revenue} currency={c} />)}
        </Card>
        <Card title="Clients by plan" subtitle={`${t.clients} clients in total`}>
          <PlanMix rows={data.by_plan} total={t.clients} />
          <p className="mt-4 text-xs text-stone-500">
            {t.clients ? `${Math.round(((t.clients - data.by_plan[0].clients) / t.clients) * 100)}% are on a paid plan.` : ''}
          </p>
        </Card>
      </div>

      <Card title="Clients" subtitle={`${clients.length} shown`} className="mt-4" action={
        <div className="flex flex-wrap gap-2">
        <label className="text-sm">
          <span className="sr-only">Search clients</span>
          <input type="search" placeholder="Search name or email" className="w-48 rounded-lg border border-stone-300 bg-white px-3 py-1.5 text-sm"
                 value={q} onChange={(e) => { setQ(e.target.value); setShown(25); }} />
        </label>
        <label className="text-sm text-stone-600">
          <span className="sr-only">Filter clients</span>
          <select className="rounded-lg border border-stone-300 bg-white px-2 py-1.5 text-sm" value={filter} onChange={(e) => { setFilter(e.target.value); setShown(25); }}>
            <option value="all">All plans</option>
            <option value="free">Free</option><option value="growth">Growth</option><option value="pro">Pro</option>
            <option value="attention">Needs attention</option>
          </select>
        </label>
        </div>}>
        <Table rowKey={(r) => r.workspace_id} rows={clients.slice(0, shown)}
               empty={<p className="pb-5 text-sm text-stone-600">No clients match.</p>}
               columns={[
                 { key: 'name', label: 'Client', render: (r) => (
                   <div><Link to={`/w/${r.workspace_id}`} className="font-medium text-stone-900 hover:underline">{r.name}</Link>
                     <p className="text-xs text-stone-500">{r.owner || 'No owner yet'}</p></div>) },
                 { key: 'plan', label: 'Plan', render: (r) => <span>{PLAN_NAME[r.plan]}{r.interval === 'year' ? ' · yearly' : ''}</span> },
                 { key: 'status', label: 'Status', render: (r) => {
                   if (r.plan === 'free') return r.status === 'canceled' ? <Pill>Cancelled</Pill> : <span className="text-stone-500">—</span>;
                   const [l, tone] = STATUS[r.status] || [r.status, 'neutral'];
                   return <span className="flex flex-wrap gap-1"><Pill tone={tone}>{l}</Pill>{r.cancel_at_period_end && <Pill tone="warn">Ends at renewal</Pill>}</span>;
                 } },
                 { key: 'source', label: 'Paid by', render: (r) => <span className="text-stone-600">{r.plan === 'free' ? '—' : SOURCE[r.source] || '—'}</span> },
                 { key: 'mrr', label: 'MRR', right: true, render: (r) => (r.mrr ? usd(r.mrr) : '—') },
                 { key: 'renews_at', label: 'Renews', render: (r) => <span className="whitespace-nowrap text-stone-600">{r.renews_at ? day(r.renews_at) : '—'}</span> },
                 { key: 'x', label: '', render: (r) => (
                   <Button size="sm" variant="ghost" onClick={() => { setEdit(r); setPlan(r.plan); setNote(r.note || ''); }}>Change plan</Button>) },
               ]} />
        {clients.length > shown && (
          <div className="pb-4 pt-3 text-center">
            <Button size="sm" onClick={() => setShown((n) => n + 50)}>Show more ({clients.length - shown} left)</Button>
          </div>
        )}
      </Card>

      <Card title="Recent payments" className="mt-4">
        <Table rowKey={(r) => r.id} rows={data.payments.slice(0, 20)}
               empty={<p className="pb-5 text-sm text-stone-600">No payments yet.</p>}
               columns={[
                 { key: 'date', label: 'Date', render: (r) => <span className="whitespace-nowrap">{day(r.date)}</span> },
                 { key: 'client', label: 'Client' },
                 { key: 'plan', label: 'Plan', render: (r) => PLAN_NAME[r.plan] || r.plan },
                 { key: 'amount', label: 'Amount', right: true, render: (r) => usd(r.amount, r.currency) },
                 { key: 'status', label: 'Status', render: (r) => <Pill tone={r.status === 'paid' ? 'good' : 'warn'}>{r.status === 'paid' ? 'Paid' : 'Failed'}</Pill> },
               ]} />
      </Card>

      {edit && (
        <Modal title={`Change plan for ${edit.name}`} onClose={() => setEdit(null)}>
          <p className="mb-4 text-sm text-stone-600">For clients you bill yourself or give a plan for free. No card is charged. Clients paying by card change their plan in Stripe.</p>
          <Field label="Plan" htmlFor="plan">
            <select id="plan" className={inputClass} value={plan} onChange={(e) => setPlan(e.target.value)}>
              <option value="free">Free</option><option value="growth">Growth</option><option value="pro">Pro</option>
            </select>
          </Field>
          <Field label="Note (only agency staff see this)" htmlFor="note">
            <input id="note" className={inputClass} maxLength={500} placeholder="e.g. Paid by bank transfer, 3-month pilot" value={note} onChange={(e) => setNote(e.target.value)} />
          </Field>
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setEdit(null)}>Cancel</Button>
            <Button variant="primary" onClick={save}>Save plan</Button>
          </div>
        </Modal>
      )}
    </div>
  );
}
