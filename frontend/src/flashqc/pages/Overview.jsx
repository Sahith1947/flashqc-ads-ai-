import { useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { ws } from '../api';
import { money, num, ratio, PROVIDER_NAME, when } from '../format';
import { useLoad } from '../useLoad';
import { Card, Empty, ErrorState, Loading, PageHeader, Status, Table } from '../ui';

const RANGES = [[7, 'Last 7 days'], [30, 'Last 30 days'], [90, 'Last 90 days']];

function Metric({ label, value, note }) {
  return (
    <div className="min-w-0">
      <dt className="text-xs text-stone-600">{label}</dt>
      <dd className="tabular mt-0.5 break-words text-xl font-semibold text-stone-900">{value}</dd>
      {note && <dd className="text-xs text-stone-500">{note}</dd>}
    </div>
  );
}

function SpendSummary({ s, currency, hasCrm, goal }) {
  const items = [
    ['Spend', money(s.spend, currency)],
    ['Cost per click', money(s.cpc, currency)],
    ['Leads', num(s.leads)],
  ];
  if (hasCrm) items.push(['Cost per qualified lead', money(s.cost_per_qualified_lead, currency), `${num(s.qualified_leads)} qualified (CRM)`]);
  else items.push(['Cost per lead', money(s.cost_per_lead, currency)]);
  if (goal === 'sales' || Number(s.purchases) > 0) {
    items.push(['Purchases', num(s.purchases)]);
    items.push(['Return on ad spend', ratio(s.roas), 'Reported by the ad platforms']);
  }
  return (
    <dl className="grid grid-cols-2 gap-x-6 gap-y-4 sm:grid-cols-3">
      {items.map(([l, v, n]) => <Metric key={l} label={l} value={v} note={n} />)}
    </dl>
  );
}

export default function Overview() {
  const { wsId } = useParams();
  const [days, setDays] = useState(30);
  const { data, error, loading, reload } = useLoad(`${ws(wsId)}/overview?days=${days}`);

  const header = (
    <PageHeader
      title="Overview"
      subtitle={data ? `${data.range.since} to ${data.range.until}, in each ad account's timezone` : null}
      action={
        <label className="text-sm">
          <span className="sr-only">Date range</span>
          <select className="rounded-md border border-stone-300 bg-white px-3 py-2" value={days} onChange={(e) => setDays(Number(e.target.value))}>
            {RANGES.map(([d, l]) => <option key={d} value={d}>{l}</option>)}
          </select>
        </label>
      }
    />
  );
  if (loading && !data) return <>{header}<Loading label="Loading your results…" /></>;
  if (error) return <>{header}<ErrorState message={error} onRetry={reload} /></>;

  const connected = data.connections.filter((c) => c.status === 'connected');
  if (!data.connections.length) {
    return (
      <>
        {header}
        <Empty title="Connect an ad account to see your results"
               action={<Link to={`/w/${wsId}/connections`} className="inline-flex rounded-md bg-coral-600 px-4 py-2 text-sm font-medium text-white hover:bg-coral-700">Connect Meta or Google</Link>}>
          We’ll pull your spend and results every hour. Nothing changes in your ad account.
        </Empty>
      </>
    );
  }
  const broken = data.connections.filter((c) => c.status !== 'connected');
  const working = data.ads.filter((a) => a.status !== 'Collecting data');

  return (
    <>
      {header}
      {broken.length > 0 && (
        <div role="alert" className="mb-4 rounded-md border border-red-200 bg-red-50 p-3 text-sm text-red-900">
          {broken.map((c) => PROVIDER_NAME[c.provider]).join(' and ')} needs attention.{' '}
          <Link className="underline" to={`/w/${wsId}/connections`}>Fix connection</Link>
        </div>
      )}

      <Card title="Which ads are working?" className="mb-6"
            action={data.has_crm ? <span className="text-xs text-stone-600">Ranked by cost per qualified lead from your CRM</span>
                                 : <span className="text-xs text-stone-600">Ranked by {data.goal === 'sales' ? 'sales results' : 'cost per lead'}</span>}>
        {data.ads.length === 0 ? (
          <Empty title="No ad results yet">Once your ads run for a day or two, we’ll show which ones bring results.</Empty>
        ) : (
          <>
            {working.length === 0 && (
              <p className="mb-3 text-sm text-stone-700">Every ad is still collecting data. We judge an ad once it has enough spend and results to be fair.</p>
            )}
            <ul className="-mx-4 divide-y divide-stone-100 sm:hidden">
              {data.ads.map((a) => (
                <li key={`${a.provider}-${a.ad_id}`} className="px-4 py-3">
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <div className="font-medium text-stone-900">{a.ad_name}</div>
                      <div className="text-xs text-stone-600">{PROVIDER_NAME[a.provider]} · {a.campaign_name}</div>
                    </div>
                    <Status value={a.status} />
                  </div>
                  <p className="mt-1 text-sm text-stone-700">{a.reason}</p>
                  <p className="tabular mt-1 text-xs text-stone-600">Spend {money(a.spend, data.currency)}</p>
                </li>
              ))}
            </ul>
            <div className="hidden sm:block">
            <Table
              rowKey={(a) => `${a.provider}-${a.ad_id}`}
              rows={data.ads}
              columns={[
                { key: 'ad', label: 'Ad', render: (a) => (
                  <div className="min-w-[12rem]">
                    <div className="font-medium text-stone-900">{a.ad_name}</div>
                    <div className="text-xs text-stone-600">{PROVIDER_NAME[a.provider]} · {a.campaign_name}</div>
                  </div>) },
                { key: 'status', label: 'Status', render: (a) => <Status value={a.status} /> },
                { key: 'reason', label: 'Why', render: (a) => <span className="block min-w-[16rem] text-stone-700">{a.reason}</span> },
                { key: 'spend', label: 'Spend', right: true, render: (a) => money(a.spend, data.currency) },
                { key: 'metric', label: data.ads[0].metric_name, right: true,
                  render: (a) => a.metric_value === null ? '—' : a.metric_name === 'ROAS' ? ratio(a.metric_value) : money(a.metric_value, data.currency) },
              ]}
            />
            </div>
          </>
        )}
      </Card>

      <div className="grid gap-6 lg:grid-cols-3">
        <Card title="What did I spend?" className="lg:col-span-2">
          {data.summary ? (
            <SpendSummary s={data.summary} currency={data.currency} hasCrm={data.has_crm} goal={data.goal} />
          ) : (
            <div className="space-y-5">
              <p className="text-sm text-stone-700">Your accounts use different currencies, so we show each one separately.</p>
              {Object.entries(data.summary_by_provider).map(([p, s]) => (
                <div key={p}>
                  <h3 className="mb-2 text-sm font-medium">{PROVIDER_NAME[p]}</h3>
                  <SpendSummary s={s} currency={data.connections.find((c) => c.provider === p)?.currency} goal={data.goal} />
                </div>
              ))}
            </div>
          )}
          {data.has_crm && data.summary?.crm_sales_value !== null && (
            <p className="mt-4 border-t border-stone-100 pt-3 text-sm text-stone-700">
              Sales recorded in your CRM: <strong className="tabular">{money(data.summary.crm_sales_value, data.currency)}</strong>.{' '}
              <span className="text-stone-600">Counted separately from what the ad platforms report.</span>
            </p>
          )}
        </Card>
        <Card title="What should I do next?">
          <ol className="list-decimal space-y-2 pl-5 text-sm text-stone-800">
            {data.next_steps.map((s) => <li key={s}>{s}</li>)}
          </ol>
          <p className="mt-4 text-xs text-stone-600">
            Last updated {when(connected.map((c) => c.last_sync_at).filter(Boolean).sort().at(-1))}.
          </p>
        </Card>
      </div>
    </>
  );
}
