import { useState } from 'react';
import { useOutletContext, useParams } from 'react-router-dom';
import { api, ws } from '../api';
import { PROVIDER_NAME, when } from '../format';
import { useToast } from '../../context/ToastContext';
import { useLoad } from '../useLoad';
import { Button, Card, Empty, ErrorState, Field, Loading, PageHeader, inputClass } from '../ui';

export default function Automation() {
  const { wsId } = useParams();
  const { workspace } = useOutletContext();
  const role = workspace?.role;
  const recs = useLoad(`${ws(wsId)}/recommendations`);
  const approvals = useLoad(`${ws(wsId)}/approvals`);
  const settings = useLoad(`${ws(wsId)}/automation`);
  const [edit, setEdit] = useState(null);
  const [busy, setBusy] = useState(false);
  const { showSuccess, showError } = useToast();
  const s = edit || settings.data;

  async function save(patch) {
    setBusy(true);
    try {
      await api(`${ws(wsId)}/automation`, { method: 'PUT', body: patch });
      showSuccess('Saved');
      setEdit(null);
      settings.reload();
    } catch (e) { showError(e.message); } finally { setBusy(false); }
  }
  async function runNow() {
    setBusy(true);
    try {
      const r = await api(`${ws(wsId)}/automation/run`, { method: 'POST' });
      showSuccess(`Checked: ${r.recommendations} suggestion(s), ${r.alerts} alert(s)${r.paused.length ? `, paused ${r.paused.length}` : ''}`);
      recs.reload();
    } catch (e) { showError(e.message); } finally { setBusy(false); }
  }
  const pending = (approvals.data || []).filter((a) => a.status === 'pending');

  return (
    <>
      <PageHeader title="Automation" subtitle="We check your accounts every hour. Suggestions explain the numbers behind them."
                  action={role !== 'viewer' && <Button variant="primary" disabled={busy} onClick={runNow}>Check now</Button>} />

      {pending.length > 0 && (
        <Card title="Waiting for approval" className="mb-6">
          <ul className="divide-y divide-stone-100">
            {pending.map((a) => (
              <li key={a.id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
                <span>{a.requested_by} wants to raise a {PROVIDER_NAME[a.provider]} daily budget from {a.payload.from} to <strong>{a.payload.to}</strong>.</span>
                {role === 'owner' ? (
                  <span className="flex gap-2">
                    <Button onClick={() => api(`${ws(wsId)}/approvals/${a.id}`, { method: 'POST', body: { approve: false } }).then(approvals.reload, (e) => showError(e.message))}>Decline</Button>
                    <Button variant="primary" onClick={() => api(`${ws(wsId)}/approvals/${a.id}`, { method: 'POST', body: { approve: true } })
                      .then((r) => { r.status === 'approved' ? showSuccess('Budget raised') : showError(r.error); approvals.reload(); }, (e) => showError(e.message))}>Approve</Button>
                  </span>
                ) : <span className="text-stone-600">Waiting for an owner</span>}
              </li>
            ))}
          </ul>
        </Card>
      )}

      <Card title="Suggestions" className="mb-6">
        {recs.loading && !recs.data && <Loading />}
        {recs.error && <ErrorState message={recs.error} onRetry={recs.reload} />}
        {recs.data && (recs.data.length === 0 ? <Empty title="Nothing needs your attention">We’ll add suggestions here when the numbers call for it.</Empty> : (
          <ul className="divide-y divide-stone-100">
            {recs.data.map((r) => (
              <li key={r.id} className="flex flex-wrap items-start justify-between gap-2 py-3">
                <div className="min-w-0 flex-1">
                  <p className="font-medium text-stone-900">{r.title}</p>
                  <p className="text-sm text-stone-700">{r.reason}</p>
                  <p className="text-xs text-stone-500">{r.provider ? PROVIDER_NAME[r.provider] : ''} · {when(r.created_at)}</p>
                </div>
                {role !== 'viewer' && <Button onClick={() => api(`${ws(wsId)}/recommendations/${r.id}/dismiss`, { method: 'POST' }).then(recs.reload)}>Dismiss</Button>}
              </li>
            ))}
          </ul>
        ))}
      </Card>

      <Card title="Settings">
        {!s ? <Loading /> : (
          <div className="grid gap-6 md:grid-cols-2">
            <div>
              <label className="mb-4 flex gap-2 text-sm">
                <input type="checkbox" disabled={role === 'viewer'} checked={s.reporting_sync_enabled}
                       onChange={(e) => save({ reporting_sync_enabled: e.target.checked })} />
                Update reports every hour
              </label>
              <Field label="Alert me when one account spends more than this in a day" htmlFor="alert" hint="Leave empty for no alert.">
                <div className="flex gap-2">
                  <input id="alert" type="number" min="0" className={inputClass} disabled={role === 'viewer'}
                         value={s.daily_budget_alert ?? ''} onChange={(e) => setEdit({ ...s, daily_budget_alert: e.target.value })} />
                  {role !== 'viewer' && <Button disabled={busy} onClick={() => save({ daily_budget_alert: s.daily_budget_alert === '' ? null : Number(s.daily_budget_alert) })}>Save</Button>}
                </div>
              </Field>
            </div>
            <div className="rounded-md border border-stone-200 p-4">
              <h3 className="mb-1 text-sm font-semibold">Auto-pause losing campaigns</h3>
              <p className="mb-3 text-xs text-stone-600">
                Off by default. When on, we pause a campaign built here only if every ad in it is marked Not working, it passed all the minimums below,
                tracking looks healthy, and its cost per result is above your limit. Every pause is logged. We never raise budgets on our own.
              </p>
              {settings.data?.server_off_switch && <p className="mb-2 text-xs text-red-800">The agency has switched auto-pause off for everyone.</p>}
              <fieldset disabled={role !== 'owner'} className="grid grid-cols-2 gap-x-3">
                <Field label="Minimum spend" htmlFor="ms"><input id="ms" type="number" className={inputClass} value={s.min_spend} onChange={(e) => setEdit({ ...s, min_spend: e.target.value })} /></Field>
                <Field label="Minimum impressions" htmlFor="mi"><input id="mi" type="number" className={inputClass} value={s.min_impressions} onChange={(e) => setEdit({ ...s, min_impressions: e.target.value })} /></Field>
                <Field label="Minimum days of data" htmlFor="md"><input id="md" type="number" className={inputClass} value={s.min_days} onChange={(e) => setEdit({ ...s, min_days: e.target.value })} /></Field>
                <Field label="Pause when cost is this many times typical" htmlFor="mx"><input id="mx" type="number" step="0.5" className={inputClass} value={s.pause_when_cost_above_multiple} onChange={(e) => setEdit({ ...s, pause_when_cost_above_multiple: e.target.value })} /></Field>
              </fieldset>
              {role === 'owner' ? (
                <div className="flex flex-wrap gap-2">
                  <Button disabled={busy || !edit} onClick={() => save({ min_spend: Number(s.min_spend), min_impressions: Number(s.min_impressions), min_days: Number(s.min_days), pause_when_cost_above_multiple: Number(s.pause_when_cost_above_multiple) })}>Save limits</Button>
                  <Button variant={s.auto_pause_enabled ? 'danger' : 'secondary'} disabled={busy} onClick={() => save({ auto_pause_enabled: !s.auto_pause_enabled })}>
                    {s.auto_pause_enabled ? 'Turn auto-pause off' : 'Turn auto-pause on'}
                  </Button>
                </div>
              ) : <p className="text-xs text-stone-600">Only the workspace owner can change this. Currently {s.auto_pause_enabled ? 'on' : 'off'}.</p>}
              <p className="mt-2 text-xs text-stone-600">Amounts are in your ad account’s currency.</p>
            </div>
          </div>
        )}
      </Card>
    </>
  );
}
