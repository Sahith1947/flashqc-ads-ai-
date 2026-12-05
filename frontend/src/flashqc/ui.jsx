import { useEffect, useRef } from 'react';

export function Button({ variant = 'secondary', className = '', ...props }) {
  const styles = {
    primary: 'bg-coral-600 text-white hover:bg-coral-700 disabled:bg-stone-300 disabled:text-stone-600',
    secondary: 'bg-white text-stone-900 border border-stone-300 hover:bg-stone-50 disabled:text-stone-400',
    danger: 'bg-red-700 text-white hover:bg-red-800 disabled:bg-stone-300',
    link: 'text-coral-700 underline underline-offset-2 hover:text-coral-800 px-0 py-0',
  }[variant];
  return (
    <button
      className={`inline-flex items-center justify-center rounded-md px-4 py-2 text-sm font-medium min-h-[40px] disabled:cursor-not-allowed ${styles} ${className}`}
      {...props}
    />
  );
}

export function Card({ title, action, children, className = '' }) {
  return (
    <section className={`rounded-lg border border-stone-200 bg-white ${className}`}>
      {(title || action) && (
        <header className="flex flex-wrap items-center justify-between gap-2 border-b border-stone-200 px-4 py-3">
          {title && <h2 className="text-base font-semibold text-stone-900">{title}</h2>}
          {action}
        </header>
      )}
      <div className="p-4">{children}</div>
    </section>
  );
}

export function PageHeader({ title, subtitle, action }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-2xl font-semibold text-stone-900">{title}</h1>
        {subtitle && <p className="mt-1 text-sm text-stone-600">{subtitle}</p>}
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

export function ErrorState({ message, onRetry }) {
  return (
    <div role="alert" className="rounded-md border border-red-200 bg-red-50 p-4 text-sm text-red-900">
      <p>{message}</p>
      {onRetry && (
        <Button variant="link" className="mt-2" onClick={onRetry}>
          Try again
        </Button>
      )}
    </div>
  );
}

export function Empty({ title, children, action }) {
  return (
    <div className="rounded-md border border-dashed border-stone-300 p-6 text-center">
      <p className="font-medium text-stone-900">{title}</p>
      {children && <p className="mx-auto mt-1 max-w-md text-sm text-stone-600">{children}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

const STATUS_STYLES = {
  Working: 'text-green-800 bg-green-50 border-green-200',
  Steady: 'text-stone-800 bg-stone-100 border-stone-200',
  'Not working': 'text-red-800 bg-red-50 border-red-200',
  'Collecting data': 'text-stone-700 bg-white border-stone-300 border-dashed',
  connected: 'text-green-800 bg-green-50 border-green-200',
  needs_account: 'text-amber-900 bg-amber-50 border-amber-200',
  needs_reconnect: 'text-red-800 bg-red-50 border-red-200',
  error: 'text-red-800 bg-red-50 border-red-200',
  not_connected: 'text-stone-700 bg-white border-stone-300',
  draft: 'text-stone-700 bg-white border-stone-300',
  paused: 'text-stone-800 bg-stone-100 border-stone-200',
  active: 'text-green-800 bg-green-50 border-green-200',
  publishing: 'text-stone-800 bg-stone-100 border-stone-200',
  publish_failed: 'text-red-800 bg-red-50 border-red-200',
};
const STATUS_LABELS = {
  connected: 'Connected', needs_account: 'Choose an account', needs_reconnect: 'Reconnect needed',
  error: 'Sync problem', not_connected: 'Not connected', draft: 'Draft', paused: 'Paused in ad account',
  active: 'Active', publishing: 'Publishing…', publish_failed: 'Publish failed',
};
export function Status({ value }) {
  return (
    <span className={`inline-block whitespace-nowrap rounded border px-2 py-0.5 text-xs font-medium ${STATUS_STYLES[value] || STATUS_STYLES.draft}`}>
      {STATUS_LABELS[value] || value}
    </span>
  );
}

export function Field({ label, hint, error, children, htmlFor }) {
  return (
    <div className="mb-4">
      <label htmlFor={htmlFor} className="mb-1 block text-sm font-medium text-stone-900">{label}</label>
      {children}
      {hint && !error && <p className="mt-1 text-xs text-stone-600">{hint}</p>}
      {error && <p className="mt-1 text-xs text-red-700">{error}</p>}
    </div>
  );
}

export const inputClass =
  'block w-full rounded-md border border-stone-300 bg-white px-3 py-2 text-sm text-stone-900 placeholder:text-stone-400 focus:border-coral-600';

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
           className="max-h-[90vh] w-full overflow-y-auto rounded-t-lg bg-white p-5 shadow-lg sm:max-w-lg sm:rounded-lg">
        <h2 className="mb-3 text-lg font-semibold text-stone-900">{title}</h2>
        {children}
      </div>
    </div>
  );
}

export function Table({ columns, rows, rowKey, empty }) {
  if (!rows.length) return empty || null;
  return (
    <div className="-mx-4 overflow-x-auto">
      <table className="min-w-full text-sm">
        <thead>
          <tr className="border-b border-stone-200 text-left text-xs uppercase tracking-wide text-stone-600">
            {columns.map((c) => (
              <th key={c.key} scope="col" className={`whitespace-nowrap px-4 py-2 font-medium ${c.right ? 'text-right' : ''}`}>
                {c.label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={rowKey(r)} className="border-b border-stone-100 last:border-0">
              {columns.map((c) => (
                <td key={c.key} className={`px-4 py-2 align-top ${c.right ? 'tabular text-right whitespace-nowrap' : ''}`}>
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
