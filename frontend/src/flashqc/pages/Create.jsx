import { useParams } from 'react-router-dom';
import { ArrowRight, Search, Users } from 'lucide-react';
import { ws } from '../api';
import { useLoad } from '../useLoad';
import { LinkButton, Loading, PageHeader, Pill } from '../ui';

export default function Create() {
  const { wsId } = useParams();
  const conns = useLoad(`${ws(wsId)}/connections`);
  if (conns.loading && !conns.data) return <Loading />;
  const ok = (p) => (conns.data || []).some((c) => c.provider === p && c.status === 'connected');
  const options = [
    { p: 'meta', to: 'meta', Icon: Users, title: 'Get enquiries on Facebook and Instagram',
      text: 'People see your ad while scrolling and send their details through a short form, without leaving the app. Good for bookings, quotes and consultations.',
      tag: 'Best place to start', steps: 'Guided, about 5 minutes' },
    { p: 'google', to: 'google', Icon: Search, title: 'Show up on Google Search',
      text: 'Your ad appears when people search for what you offer. Good when customers already look for your service.',
      tag: null, steps: 'Needs keywords and a landing page' },
  ];
  return (
    <>
      <PageHeader title="Create an ad" subtitle="Pick what you want people to do. Nothing goes live until you switch it on." />
      <ul className="grid gap-4 md:grid-cols-2">
        {options.map((o) => (
          <li key={o.p} className={`flex flex-col rounded-xl border bg-white p-6 shadow-card ${o.tag ? 'border-coral-200 ring-1 ring-coral-200' : 'border-stone-200'}`}>
            <div className="flex items-start justify-between gap-3">
              <span className="flex h-10 w-10 items-center justify-center rounded-lg bg-stone-100"><o.Icon className="h-5 w-5 text-stone-700" aria-hidden="true" /></span>
              {o.tag && <Pill tone="coral">{o.tag}</Pill>}
            </div>
            <h2 className="mt-4 text-lg font-semibold">{o.title}</h2>
            <p className="mt-2 flex-1 text-[15px] text-stone-600">{o.text}</p>
            <p className="mt-4 text-sm text-stone-500">{o.steps}</p>
            {ok(o.p) ? (
              <LinkButton to={`/w/${wsId}/create/${o.to}`} variant={o.tag ? 'primary' : 'secondary'} className="mt-4 self-start">
                Start <ArrowRight className="h-4 w-4" aria-hidden="true" />
              </LinkButton>
            ) : (
              <LinkButton to={`/w/${wsId}/connections`} className="mt-4 self-start">Connect {o.p === 'meta' ? 'Meta' : 'Google Ads'} first</LinkButton>
            )}
          </li>
        ))}
      </ul>
    </>
  );
}
