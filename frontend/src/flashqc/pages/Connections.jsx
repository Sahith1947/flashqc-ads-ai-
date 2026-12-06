import { useEffect, useState } from 'react';
import { useOutletContext, useParams, useSearchParams } from 'react-router-dom';
import { api, ws } from '../api';
import { PROVIDER_NAME, when } from '../format';
import { useToast } from '../../context/ToastContext';
import { useLoad } from '../useLoad';
import { Button, Card, ErrorState, Field, Loading, Modal, PageHeader, Status, inputClass } from '../ui';

const ERRORS = {
  declined: 'You cancelled the sign-in, so nothing was connected.',
  exchange: 'The platform didn’t accept the sign-in. Try connecting again.',
  expired: 'That connection attempt took too long. Start again.',
  invalid: 'That connection attempt couldn’t be verified. Start again from this page.',
  forbidden: 'Only workspace owners can connect ad accounts.',
};

function AccountPicker({ wsId, provider, onDone, onClose }) {
  const { data, error, loading } = useLoad(`${ws(wsId)}/connections/${provider}/accounts`);
  const [choice, setChoice] = useState('');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState(null);
  async function save() {
    setBusy(true);
    setErr(null);
    try {
      await api(`${ws(wsId)}/connections/${provider}/select`, { method: 'POST', body: { account_id: choice } });
      onDone();
    } catch (e) {
      setErr(e.message);
      setBusy(false);
    }
  }
  return (
    <Modal title={`Choose your ${PROVIDER_NAME[provider]} ad account`} onClose={onClose}>
      {loading && <Loading label="Finding your ad accounts…" />}
      {error && <ErrorState message={error} />}
      {data && data.length === 0 && <p className="text-sm">This login has no ad accounts. Sign in with the account that manages your ads.</p>}
      {data && data.length > 0 && (
        <fieldset>
          <legend className="mb-2 text-sm text-stone-600">Only accounts you can manage can be picked.</legend>
          <ul className="space-y-2">
            {data.map((a) => (
              <li key={a.id}>
                <label className={`flex gap-3 rounded-md border p-3 text-sm ${a.can_manage ? 'cursor-pointer border-stone-300' : 'border-stone-200 bg-stone-50 text-stone-500'}`}>
                  <input type="radio" name="acct" value={a.id} disabled={!a.can_manage} checked={choice === a.id}
                         onChange={() => setChoice(a.id)} className="mt-1" />
                  <span>
                    <span className="block font-medium text-stone-900">{a.name}</span>
                    <span className="block text-xs">ID {a.id} · {a.currency} · {a.timezone}</span>
                    {!a.can_manage && <span className="block text-xs">{a.why_not}</span>}
                  </span>
                </label>
              </li>
            ))}
          </ul>
        </fieldset>
      )}
      {err && <p role="alert" className="mt-3 text-sm text-red-700">{err}</p>}
      <div className="mt-5 flex justify-end gap-2">
        <Button onClick={onClose}>Cancel</Button>
        <Button variant="primary" disabled={!choice || busy} onClick={save}>{busy ? 'Connecting and syncing…' : 'Use this account'}</Button>
      </div>
    </Modal>
  );
}

function CrmSection({ wsId, isOwner }) {
  const { data, reload } = useLoad(`${ws(wsId)}/integrations`);
  const [key, setKey] = useState(null);
  const [secret, setSecret] = useState('');
  const { showSuccess, showError } = useToast();
  if (!data) return null;
  return (
    <Card title="CRM: qualified leads and sales" className="mt-6">
      <p className="mb-4 text-sm text-stone-700">
        Connect your CRM so we can rank ads by leads that turned into real customers. Each person is counted once,
        and CRM sales are shown next to (never mixed into) what Meta and Google report.
      </p>
      <div className="grid gap-6 md:grid-cols-2">
        <div>
          <h3 className="mb-1 text-sm font-medium">wacrm (WhatsApp)</h3>
          <p className="mb-2 text-xs text-stone-600">
            Sends us each new WhatsApp conversation as a lead. wacrm doesn’t share which ad a chat came from or deal
            stages, so mark qualified leads and sales with the CRM endpoint below (for example from a wacrm automation).
          </p>
          <p className="mb-2 text-xs"><span className="text-stone-600">Webhook URL for wacrm (event: conversation.created):</span><br />
            <code className="break-all">{data.wacrm.webhook_url}</code></p>
          {isOwner && (
            <div className="flex flex-wrap gap-2">
              <input aria-label="wacrm signing secret" type="password" placeholder="Paste wacrm’s signing secret (whsec_…)"
                     className={`${inputClass} flex-1`} value={secret} onChange={(e) => setSecret(e.target.value)} />
              <Button disabled={secret.length < 10} onClick={async () => {
                try { await api(`${ws(wsId)}/integrations/wacrm`, { method: 'PUT', body: { signing_secret: secret } }); setSecret(''); showSuccess('wacrm connected'); reload(); }
                catch (e) { showError(e.message); }
              }}>{data.wacrm.connected ? 'Replace secret' : 'Save'}</Button>
            </div>
          )}
          <p className="mt-2"><Status value={data.wacrm.connected ? 'connected' : 'not_connected'} /></p>
        </div>
        <div>
          <h3 className="mb-1 text-sm font-medium">Any CRM: lead and sale events</h3>
          <p className="mb-2 text-xs text-stone-600">POST lead.created, lead.qualified or sale.won events here with your key.</p>
          <p className="mb-2 text-xs"><code className="break-all">{data.crm_api.endpoint}</code></p>
          {key && (
            <div className="mb-2 rounded border border-amber-300 bg-amber-50 p-2 text-xs">
              Copy this key now; it won’t be shown again:<br /><code className="break-all">{key}</code>
            </div>
          )}
          {isOwner && (
            <Button onClick={async () => {
              try { const r = await api(`${ws(wsId)}/integrations/crm-key`, { method: 'POST' }); setKey(r.key); reload(); }
              catch (e) { showError(e.message); }
            }}>{data.crm_api.connected ? 'Replace key' : 'Create key'}</Button>
          )}
          <p className="mt-2"><Status value={data.crm_api.connected ? 'connected' : 'not_connected'} /></p>
        </div>
      </div>
      <p className="mt-4 text-xs text-stone-600">{data.leads} lead(s) recorded so far.</p>
    </Card>
  );
}

export default function Connections() {
  const { wsId } = useParams();
  const { workspace } = useOutletContext();
  const isOwner = workspace?.role === 'owner';
  const [params, setParams] = useSearchParams();
  const { data, error, loading, reload } = useLoad(`${ws(wsId)}/connections`);
  const [picker, setPicker] = useState(null);
  const [busy, setBusy] = useState(null);
  const { showSuccess, showError } = useToast();
  const choose = params.get('choose');
  const errKey = params.get('error');

  useEffect(() => {
    if (choose) setPicker(choose);
  }, [choose]);

  async function connect(provider) {
    setBusy(provider);
    try {
      const r = await api(`${ws(wsId)}/connections/${provider}/start`, { method: 'POST' });
      if (r.oauth_url) window.location.assign(r.oauth_url);
      else { setPicker(provider); setBusy(null); }
    } catch (e) {
      showError(e.message);
      setBusy(null);
    }
  }
  async function sync(provider) {
    setBusy(provider);
    try {
      const r = await api(`${ws(wsId)}/connections/${provider}/sync`, { method: 'POST' });
      r.status === 'ok' ? showSuccess(`Updated: ${r.rows} rows`) : showError(r.error || 'Sync failed');
      reload();
    } catch (e) {
      showError(e.message);
    } finally {
      setBusy(null);
    }
  }

  return (
    <>
      <PageHeader title="Connections" subtitle="Your FlashQC sign-in is separate. Here you let FlashQC read and manage ads in your own Meta and Google accounts." />
      {errKey && <div role="alert" className="mb-4 rounded-md border border-red-200 bg-red-50 p-3 text-sm text-red-900">{ERRORS[errKey] || 'Connection failed.'}</div>}
      {loading && !data && <Loading />}
      {error && <ErrorState message={error} onRetry={reload} />}
      {data && (
        <div className="grid gap-4 md:grid-cols-2">
          {data.map((c) => (
            <Card key={c.provider} title={PROVIDER_NAME[c.provider]} action={<Status value={c.status} />}>
              {c.status === 'not_connected' ? (
                <p className="mb-4 text-sm text-stone-700">
                  {c.provider === 'meta' ? 'Facebook and Instagram ads, lead forms and Pages.' : 'Search campaigns and reporting.'}{' '}
                  You’ll sign in on {PROVIDER_NAME[c.provider]}’s own page.
                </p>
              ) : (
                <dl className="mb-4 space-y-1 text-sm">
                  <div><dt className="inline text-stone-600">Account: </dt><dd className="inline">{c.account_name || 'Not chosen yet'}</dd></div>
                  {c.currency && <div><dt className="inline text-stone-600">Currency and timezone: </dt><dd className="inline">{c.currency}, {c.timezone}</dd></div>}
                  <div><dt className="inline text-stone-600">Last updated: </dt><dd className="inline">{when(c.last_sync_at)}</dd></div>
                  {c.last_error && <div className="text-red-800">{c.last_error}</div>}
                </dl>
              )}
              <div className="flex flex-wrap gap-2">
                {c.status === 'not_connected' && isOwner && (
                  <Button variant="primary" disabled={busy === c.provider} onClick={() => connect(c.provider)}>Connect {PROVIDER_NAME[c.provider]}</Button>
                )}
                {c.status === 'needs_account' && isOwner && <Button variant="primary" onClick={() => setPicker(c.provider)}>Choose account</Button>}
                {['needs_reconnect', 'error'].includes(c.status) && isOwner && (
                  <Button variant="primary" disabled={busy === c.provider} onClick={() => connect(c.provider)}>Reconnect</Button>
                )}
                {c.status === 'connected' && workspace?.role !== 'viewer' && (
                  <Button disabled={busy === c.provider} onClick={() => sync(c.provider)}>{busy === c.provider ? 'Updating…' : 'Update now'}</Button>
                )}
              </div>
              {!isOwner && c.status !== 'connected' && <p className="mt-2 text-xs text-stone-600">Ask a workspace owner to connect this account.</p>}
            </Card>
          ))}
        </div>
      )}
      <CrmSection wsId={wsId} isOwner={isOwner} />
      {picker && (
        <AccountPicker wsId={wsId} provider={picker}
          onClose={() => { setPicker(null); setParams({}); }}
          onDone={() => { setPicker(null); setParams({}); showSuccess('Account connected and first sync done'); reload(); }} />
      )}
    </>
  );
}
