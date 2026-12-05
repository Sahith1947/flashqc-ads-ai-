export function money(v, currency) {
  if (v === null || v === undefined) return '—';
  const n = Number(v);
  if (!currency) return n.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  try {
    return n.toLocaleString(undefined, { style: 'currency', currency, maximumFractionDigits: 2 });
  } catch {
    return `${currency} ${n.toFixed(2)}`;
  }
}
export const num = (v, digits = 0) =>
  v === null || v === undefined ? '—' : Number(v).toLocaleString(undefined, { maximumFractionDigits: digits });
export const ratio = (v) => (v === null || v === undefined ? '—' : `${Number(v).toFixed(2)}x`);
export const pct = (v) => (v === null || v === undefined ? '—' : `${Number(v).toFixed(2)}%`);
export function when(iso) {
  if (!iso) return 'Never';
  const d = new Date(iso);
  return d.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' });
}
export const PROVIDER_NAME = { meta: 'Meta', google: 'Google Ads' };
