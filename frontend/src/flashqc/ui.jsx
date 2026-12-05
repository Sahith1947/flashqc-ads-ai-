import { useEffect, useId, useRef, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { CircleHelp, Info, Sparkles, TriangleAlert, CheckCircle2, X } from 'lucide-react';
import { GLOSSARY } from './glossary';
import { isUpgrade } from './format';

const BTN = {
  primary: 'bg-coral-600 text-white shadow-sm hover:bg-coral-700 disabled:bg-stone-300 disabled:text-stone-600 disabled:shadow-none',
  secondary: 'bg-white text-stone-900 border border-stone-300 shadow-sm hover:bg-stone-50 disabled:text-stone-400',
  ghost: 'text-stone-700 hover:bg-stone-100 hover:text-stone-900',
  danger: 'bg-red-700 text-white hover:bg-red-800 disabled:bg-stone-300',
  link: 'text-coral-700 underline underline-offset-2 hover:text-coral-800 !px-0 !py-0 !min-h-0',
};
const btnClass = (variant, size, className) =>
  `inline-flex items-center justify-center gap-2 rounded-lg font-medium transition-colors disabled:cursor-not-allowed ${
    size === 'lg' ? 'px-5 py-3 text-base min-h-[48px]' : size === 'sm' ? 'px-3 py-1.5 text-sm min-h-[34px]' : 'px-4 py-2 text-sm min-h-[40px]'
  } ${BTN[variant]} ${className}`;

export function Button({ variant = 'secondary', size, className = '', ...props }) {
  return <button className={btnClass(variant, size, className)} {...props} />;
}

export function LinkButton({ variant = 'secondary', size, className = '', ...props }) {
  return <Link className={btnClass(variant, size, className)} {...props} />;
}

export function Card({ title, subtitle, action, children, className = '', padded = true }) {
  return (
    <section className={`rounded-xl border border-stone-200 bg-white shadow-card ${className}`}>
      {(title || action) && (
        <header className="flex flex-wrap items-start justify-between gap-2 px-5 pt-4">
          <div>
            {title && <h2 className="text-base font-semibold text-stone-900">{title}</h2>}
            {subtitle && <p className="mt-0.5 text-sm text-stone-600">{subtitle}</p>}
          </div>
          {action}
        </header>
      )}
      <div className={padded ? 'p-5' : ''}>{children}</div>
    </section>
  );
}

export function PageHeader({ title, subtitle, action, eyebrow }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-3">
      <div className="min-w-0">
        {eyebrow && <p className="mb-1 text-sm font-medium text-coral-700">{eyebrow}</p>}
        <h1 className="text-2xl font-semibold tracking-tight text-stone-900 sm:text-[28px]">{title}</h1>
        {subtitle && <p className="mt-1 max-w-2xl text-[15px] text-stone-600">{subtitle}</p>}
      </div>
      {action}
    </div>
  );
}

export function Loading({ label = 'Loading…' }) {
  return (
    <div role="status" className="flex items-center gap-3 py-10 text-sm text-stone-600">
      <span className="h-4 w-4 animate-spin rounded-full border-2 border-stone-300 border-t-coral-600" />
      {label}
    </div>
  );
}

export function Skeleton({ className = 'h-4 w-full' }) {
  return <div aria-hidden="true" className={`animate-pulse rounded-md bg-stone-200/70 ${className}`} />;
}

// The API answers 402 with a message that points to Plan & billing when a
// plan limit is hit; show that as an upgrade prompt, not as an error.
export function UpgradeNote({ message }) {
  const { wsId } = useParams();
  return (
    <div className="flex items-start gap-3 rounded-xl border border-coral-200 bg-coral-50 p-4 text-sm text-coral-900">
      <Sparkles className="mt-0.5 h-4 w-4 flex-none" aria-hidden="true" />
      <div>
        <p>{message}</p>
        {wsId && <Link to={`/w/${wsId}/billing`} className="mt-2 inline-block font-medium underline underline-offset-2">See plans</Link>}
      </div>
    </div>
  );
}

export function ErrorState({ message, onRetry }) {
  if (isUpgrade(message)) return <UpgradeNote message={message} />;
  return (
    <div role="alert" className="flex items-start gap-3 rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-900">
      <TriangleAlert className="mt-0.5 h-4 w-4 flex-none" aria-hidden="true" />
      <div>
        <p>{message}</p>
        {onRetry && <Button variant="link" className="mt-2" onClick={onRetry}>Try again</Button>}
      </div>
    </div>
  );
}

export function Empty({ title, children, action, icon: Icon }) {
  return (
    <div className="rounded-xl border border-dashed border-stone-300 bg-white/60 px-6 py-10 text-center">
      {Icon && <Icon className="mx-auto mb-3 h-6 w-6 text-stone-400" aria-hidden="true" />}
      <p className="font-medium text-stone-900">{title}</p>
      {children && <p className="mx-auto mt-1 max-w-md text-sm text-stone-600">{children}</p>}
      {action && <div className="mt-5">{action}</div>}
    </div>
  );
}

const CALLOUT = {
  info: ['border-stone-200 bg-stone-50 text-stone-800', Info],
  warn: ['border-amber-200 bg-amber-50 text-amber-950', TriangleAlert],
  good: ['border-green-200 bg-green-50 text-green-950', CheckCircle2],
  error: ['border-red-200 bg-red-50 text-red-900', TriangleAlert],
};
export function Callout({ tone = 'info', title, children, className = '' }) {
  const [cls, Icon] = CALLOUT[tone];
  return (
    <div className={`flex gap-3 rounded-lg border p-3 text-sm ${cls} ${className}`} role={tone === 'error' ? 'alert' : undefined}>
      <Icon className="mt-0.5 h-4 w-4 flex-none" aria-hidden="true" />
      <div className="min-w-0">
        {title && <p className="font-medium">{title}</p>}
        <div className={title ? 'mt-0.5' : ''}>{children}</div>
      </div>
    </div>
  );
}

const STATUS_STYLES = {
  Working: 'text-green-800 bg-green-50 ring-green-600/20',
  Steady: 'text-stone-700 bg-stone-100 ring-stone-500/20',
  'Not working': 'text-red-800 bg-red-50 ring-red-600/20',
  'Collecting data': 'text-stone-600 bg-white ring-stone-400/40',
  connected: 'text-green-800 bg-green-50 ring-green-600/20',
  needs_account: 'text-amber-900 bg-amber-50 ring-amber-600/25',
  needs_reconnect: 'text-red-800 bg-red-50 ring-red-600/20',
  error: 'text-red-800 bg-red-50 ring-red-600/20',
  not_connected: 'text-stone-600 bg-white ring-stone-400/40',
  draft: 'text-stone-600 bg-white ring-stone-400/40',
  paused: 'text-stone-700 bg-stone-100 ring-stone-500/20',
  active: 'text-green-800 bg-green-50 ring-green-600/20',
  publishing: 'text-stone-700 bg-stone-100 ring-stone-500/20',
  publish_failed: 'text-red-800 bg-red-50 ring-red-600/20',
};
const STATUS_DOT = { Working: 'bg-green-600', 'Not working': 'bg-red-600', active: 'bg-green-600', connected: 'bg-green-600',
  needs_reconnect: 'bg-red-600', error: 'bg-red-600', publish_failed: 'bg-red-600', needs_account: 'bg-amber-500' };
const STATUS_LABELS = {
  connected: 'Connected', needs_account: 'Choose an account', needs_reconnect: 'Reconnect needed',
  error: 'Sync problem', not_connected: 'Not connected', draft: 'Draft', paused: 'Paused',
  active: 'Running', publishing: 'Creating…', publish_failed: 'Couldn’t create',
};
export function Status({ value }) {
  return (
    <span className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 py-0.5 text-xs font-medium ring-1 ring-inset ${STATUS_STYLES[value] || STATUS_STYLES.draft}`}>
      {STATUS_DOT[value] && <span className={`h-1.5 w-1.5 rounded-full ${STATUS_DOT[value]}`} aria-hidden="true" />}
      {STATUS_LABELS[value] || value}
    </span>
  );
}

export function Pill({ children, tone = 'neutral' }) {
  const t = { neutral: 'bg-stone-100 text-stone-700', coral: 'bg-coral-50 text-coral-800', good: 'bg-green-50 text-green-800',
    warn: 'bg-amber-50 text-amber-900' }[tone];
  return <span className={`inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium ${t}`}>{children}</span>;
}

// A term with a plain-language explanation. Works with hover, keyboard focus and tap.
export function Term({ k, children }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  const text = GLOSSARY[k];
  if (!text) return children;
  return (
    <span className="relative inline-flex items-center gap-1">
      {children}
      <button type="button" aria-label={`What is ${typeof children === 'string' ? children : 'this'}?`} aria-describedby={open ? id : undefined}
              className="rounded-full text-stone-400 hover:text-stone-700" onClick={() => setOpen((o) => !o)}
              onMouseEnter={() => setOpen(true)} onMouseLeave={() => setOpen(false)} onFocus={() => setOpen(true)} onBlur={() => setOpen(false)}>
        <CircleHelp className="h-3.5 w-3.5" aria-hidden="true" />
      </button>
      {open && (
        <span id={id} role="tooltip"
              className="absolute left-0 top-full z-30 mt-1.5 w-64 rounded-lg bg-stone-900 px-3 py-2 text-xs font-normal normal-case leading-relaxed tracking-normal text-white shadow-lift">
          {text}
        </span>
      )}
    </span>
  );
}

export function Stat({ label, term, value, note, trend }) {
  return (
    <div className="min-w-0 rounded-xl border border-stone-200 bg-white p-4 shadow-card">
      <dt className="text-sm text-stone-600">{term ? <Term k={term}>{label}</Term> : label}</dt>
      <dd className="tabular mt-1 break-words text-2xl font-semibold tracking-tight text-stone-900">{value}</dd>
      {(note || trend) && <dd className="mt-1 flex flex-wrap items-center gap-2 text-xs text-stone-500">{trend}{note}</dd>}
    </div>
  );
}

export function Field({ label, hint, error, children, htmlFor, aside }) {
  return (
    <div className="mb-5">
      <div className="mb-1.5 flex items-baseline justify-between gap-2">
        <label htmlFor={htmlFor} className="block text-sm font-medium text-stone-900">{label}</label>
        {aside}
      </div>
      {children}
      {hint && !error && <p className="mt-1.5 text-xs text-stone-600">{hint}</p>}
      {error && <p className="mt-1.5 text-xs text-red-700">{error}</p>}
    </div>
  );
}

export const inputClass =
  'block w-full rounded-lg border border-stone-300 bg-white px-3 py-2.5 text-[15px] text-stone-900 shadow-sm placeholder:text-stone-400 focus:border-coral-600 focus:outline-none focus:ring-2 focus:ring-coral-600/20';

export function Counter({ value = '', max }) {
  const over = value.length > max;
  return <span className={`tabular text-xs ${over ? 'font-medium text-red-700' : 'text-stone-500'}`}>{value.length}/{max}</span>;
}

// Editable list of short phrases, shown as removable chips.
export function ChipsInput({ label, value, onChange, placeholder = 'Add and press Enter', max = 12 }) {
  const [draft, setDraft] = useState('');
  const add = () => {
    const v = draft.trim();
    if (v && !value.includes(v) && value.length < max) onChange([...value, v]);
    setDraft('');
  };
  return (
    <div>
      <ul className="flex flex-wrap gap-2" aria-label={label}>
        {value.map((v) => (
          <li key={v} className="inline-flex max-w-full items-center gap-1 rounded-full border border-stone-200 bg-stone-50 py-1 pl-3 pr-1 text-sm text-stone-800">
            <span className="truncate">{v}</span>
            <button type="button" aria-label={`Remove ${v}`} className="rounded-full p-0.5 text-stone-500 hover:bg-stone-200 hover:text-stone-900"
                    onClick={() => onChange(value.filter((x) => x !== v))}>
              <X className="h-3.5 w-3.5" aria-hidden="true" />
            </button>
          </li>
        ))}
      </ul>
      {value.length < max && (
        <input aria-label={`Add to ${label}`} className={`${inputClass} mt-2`} placeholder={placeholder} value={draft}
               onChange={(e) => setDraft(e.target.value)} onBlur={add}
               onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); add(); } }} />
      )}
    </div>
  );
}

export function Steps({ steps, current, onSelect }) {
  return (
    <ol className="flex gap-1.5" aria-label="Progress">
      {steps.map((s, i) => (
        <li key={s} className="min-w-0 flex-1">
          <button type="button" disabled={!onSelect || i > current} onClick={() => onSelect?.(i)}
                  aria-current={i === current ? 'step' : undefined}
                  className="group block w-full text-left disabled:cursor-default">
            <span className={`block h-1.5 rounded-full ${i <= current ? 'bg-coral-600' : 'bg-stone-200'}`} />
            <span className={`mt-2 hidden truncate text-xs sm:block ${i === current ? 'font-medium text-stone-900' : 'text-stone-500'}`}>
              {i + 1}. {s}
            </span>
          </button>
        </li>
      ))}
    </ol>
  );
}

export function Modal({ title, children, onClose }) {
  const ref = useRef(null);
  useEffect(() => {
    const prev = document.activeElement;
    ref.current?.focus();
    const onKey = (e) => e.key === 'Escape' && onClose();
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('keydown', onKey);
      prev?.focus?.();
    };
  }, [onClose]);
  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center bg-stone-900/40 p-0 sm:items-center sm:p-4">
      <div ref={ref} tabIndex={-1} role="dialog" aria-modal="true" aria-label={title}
           className="max-h-[90vh] w-full overflow-y-auto rounded-t-2xl bg-white p-6 shadow-lift sm:max-w-lg sm:rounded-2xl">
        <div className="mb-4 flex items-start justify-between gap-4">
          <h2 className="text-lg font-semibold text-stone-900">{title}</h2>
          <button type="button" aria-label="Close" onClick={onClose} className="rounded-md p-1 text-stone-500 hover:bg-stone-100">
            <X className="h-5 w-5" aria-hidden="true" />
          </button>
        </div>
        {children}
      </div>
    </div>
  );
}

export function Table({ columns, rows, rowKey, empty }) {
  if (!rows.length) return empty || null;
  return (
    <div className="-mx-5 overflow-x-auto">
      <table className="min-w-full text-sm">
        <thead>
          <tr className="border-b border-stone-200 text-left text-xs font-medium text-stone-500">
            {columns.map((c) => (
              <th key={c.key} scope="col" className={`whitespace-nowrap px-5 py-2.5 font-medium ${c.right ? 'text-right' : ''}`}>
                {c.label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={rowKey(r)} className="border-b border-stone-100 last:border-0 hover:bg-stone-50/60">
              {columns.map((c) => (
                <td key={c.key} className={`px-5 py-3 align-top ${c.right ? 'tabular text-right whitespace-nowrap' : ''}`}>
                  {c.render ? c.render(r) : r[c.key]}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
