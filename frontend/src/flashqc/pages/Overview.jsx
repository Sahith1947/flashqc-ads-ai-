import { useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { ArrowDownRight, ArrowRight, ArrowUpRight, Check, Megaphone, Plug, Rocket, Store } from 'lucide-react';
import { ws } from '../api';
import { money, num, ratio, PROVIDER_NAME, when } from '../format';
import { useLoad } from '../useLoad';
import DailyChart from '../DailyChart';
import { Callout, Card, Empty, ErrorState, LinkButton, PageHeader, Skeleton, Stat, Status, Term } from '../ui';

const RANGES = [[7, 'Last 7 days'], [30, 'Last 30 days'], [90, 'Last 90 days']];

// Change vs the previous period. For costs, going down is the good direction.
function Trend({ now, before, costLike, neutral, days }) {
  if (now === null || now === undefined || !before || Number(before) === 0) return null;
  const ch = ((Number(now) - Number(before)) / Number(before)) * 100;
  if (Math.abs(ch) < 1) return <span>Same as the {days} days before</span>;
  const up = ch > 0;
  const good = costLike ? !up : up;
  const Icon = up ? ArrowUpRight : ArrowDownRight;
  return (
    <span className={`inline-flex items-center gap-0.5 font-medium ${neutral ? 'text-stone-700' : good ? 'text-green-700' : 'text-red-700'}`}>
      <Icon className="h-3.5 w-3.5" aria-hidden="true" />
      {Math.abs(ch).toFixed(0)}% {up ? 'more' : 'less'} <span className="font-normal text-stone-500">than the {days} days before</span>
    </span>
  );
}

function Setup({ wsId, profile, meta, campaigns }) {
  const steps = [
    { done: profile?.status === 'ready', title: 'Tell us about your business', text: 'Add your website. We read it and suggest who to reach and what to say.',
      to: `/w/${wsId}/business`, cta: 'Add website', Icon: Store },
    { done: meta?.status === 'connected', title: 'Connect your Meta ad account', text: 'So we can create ads and show results. You approve access on Facebook.',
      to: `/w/${wsId}/connections`, cta: 'Connect', Icon: Plug },
    { done: (campaigns || []).length > 0, title: 'Create your first ad', text: 'A guided, step-by-step ad. It’s saved paused, so nothing spends yet.',
      to: `/w/${wsId}/create`, cta: 'Create an ad', Icon: Megaphone },
    { done: (campaigns || []).some((c) => c.status === 'active'), title: 'Turn it on', text: 'When you’re happy with it, switch it on from the ad’s page.',
      to: `/w/${wsId}/campaigns`, cta: 'Go to my ads', Icon: Rocket },
  ];
  const doneCount = steps.filter((s) => s.done).length;
  if (doneCount === steps.length) return null;
  const next = steps.findIndex((s) => !s.done);
  return (
    <Card className="mb-6" title="Get your first ad running"
          subtitle={`${doneCount} of ${steps.length} done`}
          action={<div className="h-2 w-32 overflow-hidden rounded-full bg-stone-100" aria-hidden="true"><div className="h-full bg-coral-600" style={{ width: `${(doneCount / steps.length) * 100}%` }} /></div>}>
      <ol className="grid gap-3 md:grid-cols-2 xl:grid-cols-4">
        {steps.map((s, i) => (
          <li key={s.title} className={`flex flex-col rounded-lg border p-4 ${i === next ? 'border-coral-200 bg-coral-50/50' : 'border-stone-200'}`}>
            <div className="flex items-center gap-2">
              <span className={`flex h-6 w-6 flex-none items-center justify-center rounded-full text-xs font-semibold ${s.done ? 'bg-green-600 text-white' : i === next ? 'bg-coral-600 text-white' : 'bg-stone-200 text-stone-600'}`}>
                {s.done ? <Check className="h-3.5 w-3.5" aria-label="Done" /> : i + 1}
              </span>
              <p className={`text-sm font-medium ${s.done ? 'text-stone-500 line-through' : 'text-stone-900'}`}>{s.title}</p>
            </div>
            <p className="mt-2 flex-1 text-sm text-stone-600">{s.text}</p>
            {!s.done && (
              <LinkButton to={s.to} size="sm" variant={i === next ? 'primary' : 'secondary'} className="mt-3 self-start">{s.cta}</LinkButton>
            )}
          </li>
        ))}
      </ol>
    </Card>
  );
}

function AdRow({ a, currency }) {
  return (
    <li className="flex flex-col gap-2 py-4 sm:flex-row sm:items-start sm:gap-4">
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-medium text-stone-900">{a.ad_name}</span>
          <Status value={a.status} />
        </div>
        <p className="mt-0.5 text-xs text-stone-500">{PROVIDER_NAME[a.provider]} · {a.campaign_name}</p>
        <p className="mt-1.5 text-sm text-stone-700">{a.reason}</p>
      </div>
      <dl className="tabular flex gap-6 text-sm sm:w-48 sm:justify-end sm:text-right">
        <div><dt className="text-xs text-stone-500">Spent</dt><dd className="font-medium">{money(a.spend, currency)}</dd></div>
        <div><dt className="text-xs text-stone-500">{a.metric_name}</dt>
          <dd className="font-medium">{a.metric_value === null ? '—' : a.metric_name === 'ROAS' ? ratio(a.metric_value) : money(a.metric_value, currency)}</dd></div>
      </dl>
    </li>
  );
}

export default function Overview() {
  const { wsId } = useParams();
  const [days, setDays] = useState(30);
  const { data, error, loading, reload } = useLoad(`${ws(wsId)}/overview?days=${days}`);
  const profile = useLoad(`${ws(wsId)}/profile`);
  const campaigns = useLoad(`${ws(wsId)}/campaigns`);
  const ins = useLoad(`${ws(wsId)}/insights?explain=true`);

  const name = profile.data?.name || data?.workspace?.name?.replace(' (demo)', '');
  const header = (
    <PageHeader eyebrow={data ? `${data.range.since} to ${data.range.until}` : ' '} title={name || 'Home'}
      subtitle="How your ads are doing, and what to do next."
      action={
        <label className="text-sm">
          <span className="sr-only">Date range</span>
          <select className="rounded-lg border border-stone-300 bg-white px-3 py-2 shadow-sm" value={days} onChange={(e) => setDays(Number(e.target.value))}>
            {RANGES.map(([d, l]) => <option key={d} value={d}>{l}</option>)}
          </select>
        </label>
      } />
  );
  if (loading && !data) {
    return (
      <>{header}
        <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-28" />)}</div>
        <Skeleton className="mt-6 h-64" />
      </>
    );
  }
  if (error) return <>{header}<ErrorState message={error} onRetry={reload} /></>;

  const meta = data.connections.find((c) => c.provider === 'meta');
  const setup = <Setup wsId={wsId} profile={profile.data} meta={meta} campaigns={campaigns.data} />;
  if (!data.connections.length) {
    return (
      <>{header}{setup}
        <Empty icon={Plug} title="Your results will show here"
               action={<LinkButton variant="primary" to={`/w/${wsId}/connections`}>Connect an ad account</LinkButton>}>
          Once an ad account is connected we update spend and results every hour. Connecting changes nothing in your account.
        </Empty>
      </>
    );
  }
  const broken = data.connections.filter((c) => c.status !== 'connected');
  const s = data.summary;
  const prev = data.previous;
  const cur = data.currency;
  const working = data.ads.filter((a) => a.status !== 'Collecting data');
  const top = data.ads.slice(0, 5);

  return (
    <>
      {header}
      {broken.length > 0 && (
        <Callout tone="error" className="mb-4" title={`${broken.map((c) => PROVIDER_NAME[c.provider]).join(' and ')} needs attention`}>
          We can’t update results until it’s fixed. <Link className="underline" to={`/w/${wsId}/connections`}>Fix the connection</Link>
        </Callout>
      )}
      {setup}

      {s ? (
        <dl className="grid grid-cols-2 gap-3 sm:gap-4 lg:grid-cols-4">
          <Stat label="Spent" term="spend" value={money(s.spend, cur)} trend={<Trend now={s.spend} before={prev?.spend} days={days} neutral />} />
          <Stat label="Leads" term="leads" value={num(s.leads)} trend={<Trend now={s.leads} before={prev?.leads} days={days} />} />
          {data.has_crm
            ? <Stat label="Cost per qualified lead" term="cpql" value={money(s.cost_per_qualified_lead, cur)} note={`${num(s.qualified_leads)} qualified in your CRM`} />
            : <Stat label="Cost per lead" term="cpl" value={money(s.cost_per_lead, cur)} trend={<Trend now={s.cost_per_lead} before={prev?.cost_per_lead} days={days} costLike />} />}
          {s.roas !== null && Number(s.purchases) > 0
            ? <Stat label="Return on ad spend" term="roas" value={ratio(s.roas)} note="As reported by the ad platforms" />
            : <Stat label="Cost per click" term="cpc" value={money(s.cpc, cur)} trend={<Trend now={s.cpc} before={prev?.cpc} days={days} costLike />} />}
        </dl>
      ) : (
        <Callout tone="info">Your Meta and Google accounts use different currencies, so we don’t add them together. See each one under <Link className="underline" to={`/w/${wsId}/reports`}>Results</Link>.</Callout>
      )}

      {data.daily && (
        <Card className="mt-6" title="Day by day" subtitle="Yesterday is the latest full day. Hover a bar for the exact number.">
          <div className="grid gap-8 md:grid-cols-2">
            <DailyChart title="Spent" data={data.daily} dataKey="spend" format={(v) => money(v, cur)} />
            <DailyChart title="Leads" data={data.daily} dataKey="leads" format={(v) => num(v)} color="#57534e" />
          </div>
        </Card>
      )}

      <div className="mt-6 grid gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-2" title="Which ads are working?"
              subtitle={data.has_crm ? 'Ranked by cost per qualified lead from your CRM.' : `Ranked by ${data.goal === 'sales' ? 'sales results' : 'cost per lead'}. We only judge an ad once it has enough data to be fair.`}
              action={data.ads.length > 5 && <Link className="text-sm text-coral-700 underline underline-offset-2" to={`/w/${wsId}/reports`}>All {data.ads.length} ads</Link>}>
          {data.ads.length === 0 ? (
            <Empty title="No ad results yet">Once your ads run for a day or two, we’ll show which ones bring results.</Empty>
          ) : (
            <>
              {working.length === 0 && <p className="text-sm text-stone-700">Every ad is still collecting data.</p>}
              <ul className="-my-4 divide-y divide-stone-100">{top.map((a) => <AdRow key={`${a.provider}-${a.ad_id}`} a={a} currency={cur} />)}</ul>
            </>
          )}
        </Card>

        <div className="space-y-6">
          <Card title="What to do next">
            {ins.data?.summary && (
              <p className="mb-4 rounded-lg bg-stone-50 p-3 text-sm leading-relaxed text-stone-800">
                {ins.data.summary}
                <span className="mt-1 block text-xs text-stone-500">{ins.data.summary_source === 'ai' ? 'Written by AI from your numbers' : 'Based on your numbers'}</span>
              </p>
            )}
            <ol className="space-y-3 text-sm text-stone-800">
              {data.next_steps.map((t, i) => (
                <li key={t} className="flex gap-3">
                  <span className="tabular flex h-5 w-5 flex-none items-center justify-center rounded-full bg-stone-100 text-xs font-medium text-stone-600">{i + 1}</span>
                  {t}
                </li>
              ))}
            </ol>
            <Link to={`/w/${wsId}/insights`} className="mt-4 inline-flex items-center gap-1 text-sm font-medium text-coral-700 hover:text-coral-800">
              See all insights <ArrowRight className="h-4 w-4" aria-hidden="true" />
            </Link>
          </Card>
          {data.has_crm && s?.crm_sales_value !== null && s && (
            <Card title="Sales in your CRM">
              <p className="tabular text-2xl font-semibold">{money(s.crm_sales_value, cur)}</p>
              <p className="mt-1 text-sm text-stone-600">Recorded by your team. Counted separately from what the ad platforms report.</p>
            </Card>
          )}
          <p className="px-1 text-xs text-stone-500">
            <Term k="benchmark">How we compare</Term> · Updated {when(data.connections.map((c) => c.last_sync_at).filter(Boolean).sort().at(-1))}
          </p>
        </div>
      </div>
    </>
  );
}
