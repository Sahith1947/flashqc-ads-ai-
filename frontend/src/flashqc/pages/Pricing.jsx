import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useAuth } from '../auth';
import { Logo } from '../Brand';
import PlanCards, { IntervalToggle } from '../PlanCards';
import { ErrorState, LinkButton, Loading } from '../ui';
import { useLoad } from '../useLoad';

const FAQ = [
  ['Does the price include ad spend?', 'No. You pay Meta or Google for your ads directly, on your own ad account. Our plan is for the software.'],
  ['Can I change plans later?', 'Yes. Upgrade or downgrade any time from Plan & billing. Paid plans can be cancelled at the end of the period.'],
  ['What happens after the Growth trial?', 'You choose whether to keep it. If you don’t add a card, you go back to Free and keep your data.'],
  ['Is my data safe?', 'Ad account access is encrypted on our servers and never shown in the browser. You can disconnect any time.'],
];

export default function Pricing() {
  const { me } = useAuth();
  const navigate = useNavigate();
  const { data, error, loading } = useLoad('/fq/plans');
  const [interval, setPeriod] = useState('month');
  const ws = me?.workspaces?.[0];
  return (
    <div className="min-h-screen bg-canvas">
      <header className="mx-auto flex max-w-6xl items-center justify-between px-5 py-6 sm:px-10">
        <Logo className="text-lg" />
        {me ? <LinkButton to="/">Open dashboard</LinkButton> : <LinkButton to="/login">Sign in</LinkButton>}
      </header>
      <main className="mx-auto max-w-6xl px-5 pb-20 sm:px-10">
        <div className="mx-auto max-w-2xl pt-6 text-center sm:pt-12">
          <h1 className="text-3xl font-semibold tracking-tight text-stone-900 sm:text-4xl">Start free. Pay when ads are working.</h1>
          <p className="mt-3 text-[17px] text-stone-600">Every plan includes website reading, guided Meta ads and plain-English insights.</p>
          <div className="mt-8"><IntervalToggle value={interval} onChange={setPeriod} /></div>
        </div>
        <div className="mt-10">
          {loading && <Loading />}
          {error && <ErrorState message={error} />}
          {data && (
            <PlanCards plans={data.plans} interval={interval} action={(p) => ({
              label: p.id === 'free' ? 'Start free' : p.trial_days ? `Try ${p.name} free for ${p.trial_days} days` : `Choose ${p.name}`,
              onClick: () => navigate(ws ? `/w/${ws.id}/billing?plan=${p.id}&interval=${interval}` : '/signup'),
            })} />
          )}
        </div>
        <p className="mt-6 text-center text-sm text-stone-500">Prices in US dollars, before any local tax.</p>
        <section className="mx-auto mt-16 max-w-3xl">
          <h2 className="text-xl font-semibold text-stone-900">Questions</h2>
          <dl className="mt-4 divide-y divide-stone-200 rounded-xl border border-stone-200 bg-white shadow-card">
            {FAQ.map(([q, a]) => (
              <div key={q} className="px-5 py-4">
                <dt className="font-medium text-stone-900">{q}</dt>
                <dd className="mt-1 text-sm text-stone-600">{a}</dd>
              </div>
            ))}
          </dl>
        </section>
      </main>
    </div>
  );
}
