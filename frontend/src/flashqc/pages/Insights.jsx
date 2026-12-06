import { Link, useParams } from 'react-router-dom';
import { CheckCircle2, Info, Lightbulb, TriangleAlert } from 'lucide-react';
import { ws } from '../api';
import { money, PROVIDER_NAME } from '../format';
import { useLoad } from '../useLoad';
import { Card, Empty, ErrorState, LinkButton, Loading, PageHeader, Term } from '../ui';

const ICON = { warn: [TriangleAlert, 'text-amber-700', 'Needs attention'], good: [CheckCircle2, 'text-green-700', 'Going well'],
  info: [Info, 'text-stone-500', 'Worth knowing'] };
const METRICS = [['cpl', 'Cost per lead', 'cpl', true], ['cpc', 'Cost per click', 'cpc', true], ['ctr', 'Click-through rate', 'ctr', false]];

// Where the middle half of similar businesses sits, on a simple scale.
function Range({ m, fmt, yours }) {
  const lo = m.p25, hi = m.p75, pad = (hi - lo) * 0.6 || hi * 0.2 || 1;
  const min = Math.max(0, Math.min(lo, yours ?? lo) - pad), max = Math.max(hi, yours ?? hi) + pad;
  const pos = (v) => `${((v - min) / (max - min)) * 100}%`;
  return (
    <div>
      <div className="relative h-2 rounded-full bg-stone-100" aria-hidden="true">
        <div className="absolute inset-y-0 rounded-full bg-stone-300" style={{ left: pos(lo), width: `calc(${pos(hi)} - ${pos(lo)})` }} />
        <div className="absolute -top-1 h-4 w-0.5 bg-stone-500" style={{ left: pos(m.median) }} />
        {yours != null && <div className="absolute -top-1.5 h-5 w-5 -translate-x-1/2 rounded-full border-2 border-white bg-coral-600 shadow" style={{ left: pos(yours) }} />}
      </div>
      <p className="tabular mt-2 text-sm text-stone-700">
        {yours != null && <><span className="inline-block h-2.5 w-2.5 rounded-full bg-coral-600 align-middle" aria-hidden="true" /> You: <strong className="font-medium">{fmt(yours)}</strong> · </>}
        Middle half: {fmt(lo)} to {fmt(hi)} · typical {fmt(m.median)}
      </p>
    </div>
  );
}

export default function Insights() {
  const { wsId } = useParams();
  const { data, error, loading, reload } = useLoad(`${ws(wsId)}/insights?explain=true`);
  const head = <PageHeader title="Insights" subtitle="What your numbers say, worked out from the results we store for you and from similar businesses." />;
  if (loading && !data) return <>{head}<Loading label="Working out your insights…" /></>;
  if (error) return <>{head}<ErrorState message={error} onRetry={reload} /></>;

  return (
    <>
      {head}
      <Card className="mb-6">
        <div className="flex gap-4">
          <div className="hidden h-10 w-10 flex-none items-center justify-center rounded-full bg-coral-50 sm:flex">
            <Lightbulb className="h-5 w-5 text-coral-700" aria-hidden="true" />
          </div>
          <div>
            <h2 className="text-base font-semibold">In short</h2>
            <p className="mt-1 text-[15px] leading-relaxed text-stone-800">{data.summary}</p>
            <p className="mt-2 text-xs text-stone-500">
              {data.summary_source === 'ai' ? 'Written by AI from the findings below. It doesn’t add numbers of its own.' : 'Written from the findings below.'}
            </p>
          </div>
        </div>
      </Card>

      <div className="grid gap-6 lg:grid-cols-5">
        <section className="lg:col-span-3">
          <h2 className="mb-3 text-base font-semibold">Findings</h2>
          {data.items.length === 0 ? (
            <Empty icon={Lightbulb} title="Nothing stands out yet">Findings appear once your ads have about a week of results.</Empty>
          ) : (
            <ul className="space-y-3">
              {data.items.map((i) => {
                const [Icon, color, label] = ICON[i.severity];
                return (
                  <li key={i.title} className="rounded-xl border border-stone-200 bg-white p-4 shadow-card">
                    <div className="flex gap-3">
                      <Icon className={`mt-0.5 h-5 w-5 flex-none ${color}`} aria-label={label} />
                      <div className="min-w-0">
                        <p className="font-medium text-stone-900">{i.title}</p>
                        <p className="mt-1 text-sm text-stone-700">{i.detail}</p>
                        {i.provider && <p className="mt-2 text-xs text-stone-500">{PROVIDER_NAME[i.provider]}</p>}
                      </div>
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </section>

        <section className="lg:col-span-2">
          <h2 className="mb-3 text-base font-semibold">
            <Term k="benchmark">{data.category_label ? `Similar ${data.category_label.toLowerCase()} businesses` : 'Similar businesses'}</Term>
          </h2>
          {!data.category ? (
            <Empty title="Tell us what you do first" action={<LinkButton to={`/w/${wsId}/business`} variant="primary">Add your website</LinkButton>}>
              We compare you with businesses of the same type.
            </Empty>
          ) : data.benchmarks.length === 0 ? (
            <Empty title="Not enough similar businesses yet">
              We show a comparison once at least {data.min_workspaces} {data.category_label.toLowerCase()} businesses with results use FlashQC.
            </Empty>
          ) : (
            <div className="space-y-4">
              {data.benchmarks.map((b) => (
                <Card key={`${b.provider}-${b.currency}`} title={PROVIDER_NAME[b.provider]}
                      subtitle={`${b.workspaces} businesses, last ${b.window_days} days, in ${b.currency}`}>
                  <div className="space-y-5">
                    {METRICS.filter(([k]) => b.metrics[k]).map(([k, label, term]) => (
                      <div key={k}>
                        <p className="mb-2 text-sm font-medium"><Term k={term}>{label}</Term></p>
                        <Range m={b.metrics[k]} yours={b.yours?.[k]} fmt={k === 'ctr' ? (v) => `${(v * 100).toFixed(2)}%` : (v) => money(v, b.currency)} />
                      </div>
                    ))}
                  </div>
                </Card>
              ))}
              <p className="text-xs text-stone-500">No single business can be identified. Compare with your own numbers on <Link className="underline" to={`/w/${wsId}/reports`}>Results</Link>.</p>
            </div>
          )}
        </section>
      </div>
    </>
  );
}
