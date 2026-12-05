import { Check } from 'lucide-react';
import { Button } from './ui';

export function IntervalToggle({ value, onChange }) {
  const opt = (v, label) => (
    <button type="button" role="radio" aria-checked={value === v} onClick={() => onChange(v)}
            className={`rounded-md px-3 py-1.5 text-sm font-medium ${value === v ? 'bg-white text-stone-900 shadow-card' : 'text-stone-600 hover:text-stone-900'}`}>
      {label}
    </button>
  );
  return (
    <div role="radiogroup" aria-label="Billing period" className="inline-flex rounded-lg bg-stone-200/70 p-1">
      {opt('month', 'Monthly')}{opt('year', 'Yearly · 2 months free')}
    </div>
  );
}

// action(plan) returns { label, onClick, disabled, variant } or null.
export default function PlanCards({ plans, interval, current, action }) {
  return (
    <div className="grid gap-4 lg:grid-cols-3">
      {plans.map((p) => {
        const featured = p.id === 'growth';
        const price = interval === 'year' ? Math.round(p.yearly_usd / 12) : p.monthly_usd;
        const a = action(p);
        return (
          <section key={p.id} aria-label={`${p.name} plan`}
                   className={`relative flex flex-col rounded-xl border bg-white p-6 shadow-card ${featured ? 'border-coral-400 ring-1 ring-coral-400' : 'border-stone-200'}`}>
            {featured && <span className="absolute -top-3 left-6 rounded-full bg-coral-600 px-2.5 py-0.5 text-xs font-medium text-white">Most popular</span>}
            <div className="flex items-baseline justify-between gap-2">
              <h3 className="text-lg font-semibold text-stone-900">{p.name}</h3>
              {current === p.id && <span className="rounded-full bg-stone-100 px-2 py-0.5 text-xs font-medium text-stone-700">Your plan</span>}
            </div>
            <p className="mt-1 text-sm text-stone-600">{p.tagline}</p>
            <p className="mt-5 flex items-baseline gap-1">
              <span className="tabular text-4xl font-semibold tracking-tight text-stone-900">${price}</span>
              <span className="text-sm text-stone-500">/ month</span>
            </p>
            <p className="mt-1 h-5 text-xs text-stone-500">
              {p.monthly_usd === 0 ? 'Free forever' : interval === 'year' ? `$${p.yearly_usd} billed once a year` : 'Billed monthly, cancel any time'}
            </p>
            <ul className="mt-5 flex-1 space-y-2.5">
              {p.highlights.map((h) => (
                <li key={h} className="flex gap-2.5 text-sm text-stone-700">
                  <Check className="mt-0.5 h-4 w-4 flex-none text-coral-600" aria-hidden="true" />{h}
                </li>
              ))}
            </ul>
            {a && (
              <Button variant={a.variant || (featured ? 'primary' : 'secondary')} className="mt-6 w-full" onClick={a.onClick} disabled={a.disabled}>
                {a.label}
              </Button>
            )}
          </section>
        );
      })}
    </div>
  );
}
