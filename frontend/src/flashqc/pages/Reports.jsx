import { useState } from 'react';
import { useParams } from 'react-router-dom';
import { useAuth } from '../auth';
import { api, ws } from '../api';
import { money, num, pct, ratio, PROVIDER_NAME } from '../format';
import { useToast } from '../../context/ToastContext';
import { useLoad } from '../useLoad';
import { Button, Card, LinkButton, Empty, ErrorState, Field, Loading, PageHeader, Table, inputClass } from '../ui';

const GROUPS = [['campaign', 'Campaign'], ['ad', 'Ad'], ['country', 'Country'], ['day', 'Day']];

function RoiBox({ wsId, range, currency }) {
  const [costs, setCosts] = useState('');
  const [res, setRes] = useState(null);
  const [err, setErr] = useState(null);
  return (
    <Card title="Return on investment" className="mt-6">
      <p className="mb-3 text-sm text-stone-700">ROI needs your real sales (from your CRM) and your other costs. We don’t estimate either.</p>
      <div className="flex max-w-md flex-wrap items-end gap-2">
        <div className="flex-1">
          <Field label={`Other costs for this period${currency ? ` (${currency})` : ''}`} htmlFor="oc" hint="Product cost, fees, delivery.">
            <input id="oc" type="number" min="0" className={inputClass} value={costs} onChange={(e) => setCosts(e.target.value)} />
          </Field>
        </div>
        <Button className="mb-4" onClick={async () => {
          setErr(null);
          try { setRes(await api(`${ws(wsId)}/roi`, { method: 'POST', body: { since: range.since, until: range.until, other_costs: costs === '' ? null : Number(costs) } })); }
          catch (e) { setErr(e.message); }
        }}>Calculate</Button>
      </div>
      {err && <p className="text-sm text-red-700">{err}</p>}
      {res && (res.roi === null ? <p className="text-sm text-stone-700">{res.reason}</p> : (
        <p className="text-sm">ROI <strong className="tabular">{res.roi}%</strong>: CRM sales {money(res.revenue, currency)} minus ad spend {money(res.ad_spend, currency)} and other costs {money(res.other_costs, currency)}.</p>
      ))}
    </Card>
  );
}

export default function Reports() {
  const { wsId } = useParams();
  const [provider, setProvider] = useState('meta');
  const [group, setGroup] = useState('campaign');
  const [days, setDays] = useState(30);
  const [country, setCountry] = useState('');
  const qs = `provider=${provider}&group=${group}&days=${days}${country ? `&country=${country}` : ''}`;
  const { data: loaded, error, loading, reload } = useLoad(`${ws(wsId)}/reports?${qs}`);
  const data = error ? null : loaded; // never show an older range under a new label
  const { showError } = useToast();
  const { me } = useAuth();
  const free = (me.workspaces.find((w) => w.id === wsId)?.plan || 'free') === 'free';
  const cur = data?.account?.currency;

  async function download() {
    try {
      const res = await api(`${ws(wsId)}/reports.csv?${qs}`, { raw: true });
      const url = URL.createObjectURL(await res.blob());
      const a = document.createElement('a');
      a.href = url;
      a.download = (res.headers.get('Content-Disposition') || '').split('filename="')[1]?.replace('"', '') || 'report.csv';
      a.click();
      URL.revokeObjectURL(url);
    } catch (e) { showError(e.message); }
  }

  const select = 'rounded-md border border-stone-300 bg-white px-3 py-2 text-sm';
  return (
    <>
      <PageHeader title="Reports" subtitle={data?.account ? `${data.account.name} · ${data.account.currency} · ${data.account.timezone}` : null}
                  action={free
                    ? <LinkButton to={`/w/${wsId}/billing`} title="CSV export is on the Growth plan">Download CSV · Growth</LinkButton>
                    : <Button variant="primary" onClick={download} disabled={!data?.rows?.length}>Download CSV</Button>} />
      <div className="mb-4 flex flex-wrap gap-2" role="group" aria-label="Filters">
        <div className="inline-flex rounded-md border border-stone-300 bg-white p-0.5" role="tablist" aria-label="Platform">
          {['meta', 'google'].map((p) => (
            <button key={p} role="tab" aria-selected={provider === p} onClick={() => { setProvider(p); setCountry(''); }}
                    className={`rounded px-3 py-1.5 text-sm ${provider === p ? 'bg-stone-900 text-white' : 'text-stone-700'}`}>{PROVIDER_NAME[p]}</button>
          ))}
        </div>
        <label><span className="sr-only">Group by</span>
          <select className={select} value={group} onChange={(e) => setGroup(e.target.value)}>
            {GROUPS.map(([v, l]) => <option key={v} value={v}>By {l.toLowerCase()}</option>)}
          </select></label>
        <label><span className="sr-only">Date range</span>
          <select className={select} value={days} onChange={(e) => setDays(Number(e.target.value))}>
            {[7, 14, 30, 90].map((d) => <option key={d} value={d}>Last {d} days{free && d > 30 ? ' · Growth' : ''}</option>)}
          </select></label>
        <label><span className="sr-only">Country</span>
          <select className={select} value={country} onChange={(e) => setCountry(e.target.value)}>
            <option value="">All countries</option>
            {(data?.countries || []).map((c) => <option key={c} value={c}>{c}</option>)}
          </select></label>
      </div>
      {loading && !data && <Loading />}
      {error && <ErrorState message={error} onRetry={reload} />}
      {data && !data.account && <Empty title={`${PROVIDER_NAME[provider]} isn’t connected`}>Connect it on the Connections tab to see this report.</Empty>}
      {data?.account && (
        <Card>
          {data.notes.map((n) => <p key={n} className="mb-2 text-xs text-stone-600">{n}</p>)}
          <Table rows={data.rows} rowKey={(r) => r.key}
            empty={<Empty title="No delivery in this period">Try a longer date range or another country.</Empty>}
            columns={[
              { key: 'name', label: GROUPS.find((g) => g[0] === group)[1], render: (r) => <span className="font-medium">{r.name}</span> },
              { key: 'spend', label: 'Spend', right: true, render: (r) => money(r.spend, cur) },
              { key: 'impressions', label: 'Impressions', right: true, render: (r) => num(r.impressions) },
              { key: 'clicks', label: 'Clicks', right: true, render: (r) => num(r.clicks) },
              { key: 'ctr', label: 'CTR', right: true, render: (r) => pct(r.ctr) },
              { key: 'cpc', label: 'CPC', right: true, render: (r) => money(r.cpc, cur) },
              { key: 'leads', label: 'Leads', right: true, render: (r) => num(r.leads, 1) },
              { key: 'cpl', label: 'Cost per lead', right: true, render: (r) => money(r.cost_per_lead, cur) },
              { key: 'purchases', label: 'Purchases', right: true, render: (r) => num(r.purchases, 1) },
              { key: 'roas', label: 'ROAS', right: true, render: (r) => ratio(r.roas) },
            ]} />
          <p className="mt-4 border-t border-stone-100 pt-3 text-sm text-stone-700">
            {data.crm.connected
              ? <>From your CRM for the same dates: {num(data.crm.qualified_leads)} qualified leads, {money(data.crm.sales_value, cur)} in sales. These are your records, kept separate from the platform-reported results above.</>
              : 'Results above are what the platform reports. Connect your CRM to see qualified leads and real sales next to them.'}
          </p>
        </Card>
      )}
      {data?.account && <RoiBox wsId={wsId} range={data.range} currency={cur} />}
    </>
  );
}
