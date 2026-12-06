import { useState } from 'react';
import { Link, useOutletContext, useParams } from 'react-router-dom';
import { api, ws } from '../api';
import { money } from '../format';
import { useToast } from '../../context/ToastContext';
import { useLoad } from '../useLoad';
import AdPreview from '../AdPreview';
import { Button, Card, ErrorState, Field, Loading, Modal, PageHeader, Status, inputClass } from '../ui';

function Row({ label, children }) {
  return (
    <div className="grid gap-1 border-b border-stone-100 py-2 last:border-0 sm:grid-cols-[12rem_1fr]">
      <dt className="text-sm text-stone-600">{label}</dt>
      <dd className="text-sm text-stone-900">{children}</dd>
    </div>
  );
}

export default function CampaignDetail() {
  const { wsId, draftId } = useParams();
  const { workspace } = useOutletContext();
  const role = workspace?.role;
  const draft = useLoad(`${ws(wsId)}/campaigns/${draftId}/preview`);
  const [d, setD] = useState(null);
  const list = useLoad(`${ws(wsId)}/campaigns`);
  const current = d || list.data?.find((x) => x.id === draftId);
  const [busy, setBusy] = useState(false);
  const [activateOpen, setActivateOpen] = useState(false);
  const [confirmName, setConfirmName] = useState('');
  const [ack, setAck] = useState(false);
  const [budget, setBudget] = useState('');
  const [live, setLive] = useState(null);
  const { showSuccess, showError, showInfo } = useToast();

  if (draft.loading || list.loading) return <Loading />;
  if (draft.error) return <ErrorState message={draft.error} onRetry={draft.reload} />;
  const p = draft.data;

  async function run(path, body, done) {
    setBusy(true);
    try {
      const r = await api(`${ws(wsId)}/campaigns/${draftId}/${path}`, { method: 'POST', body });
      if (r.id) setD(r);
      if (r.live !== undefined) setLive(r.live);
      done?.(r);
    } catch (e) {
      showError(e.message);
    } finally {
      setBusy(false);
    }
  }

  const status = current?.status;
  let primary = null;
  if (['draft', 'publish_failed'].includes(status) && role !== 'viewer') {
    primary = (
      <Button variant="primary" disabled={busy || p.problems.length > 0}
              onClick={() => run('publish', undefined, (r) => r.status === 'paused' ? showSuccess('Created in your ad account, paused.') : showError(r.provider_error || 'Publishing failed'))}>
        {busy ? 'Creating…' : status === 'publish_failed' ? 'Try again' : 'Create paused campaign'}
      </Button>
    );
  } else if (status === 'paused' && role === 'owner') {
    primary = <Button variant="primary" onClick={() => setActivateOpen(true)}>Turn on campaign</Button>;
  }

  return (
    <>
      <PageHeader title={current?.name || p.campaign_name} subtitle={<span className="inline-flex items-center gap-2"><Status value={status} /> {p.account.platform}</span>} action={primary} />
      {status === 'paused' && role !== 'owner' && <p className="mb-4 text-sm text-stone-700">Created and paused. A workspace owner can turn it on.</p>}
      {current?.provider_error && <div role="alert" className="mb-4 rounded-md border border-red-200 bg-red-50 p-3 text-sm text-red-900">{current.provider_error}</div>}
      {p.problems.length > 0 && (
        <div className="mb-4 rounded-md border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
          Before you can publish: {p.problems.join(' ')}
        </div>
      )}

      <Card title={status === 'draft' ? 'Exactly what will be created' : 'What was created'} className="mb-6">
        <dl>
          <Row label="Ad account">{p.account.name} <span className="text-stone-500">({p.account.id}, {p.account.currency}, {p.account.timezone})</span></Row>
          <Row label="Campaign name">{p.campaign_name}</Row>
          <Row label="Type">{p.type}</Row>
          <Row label="Daily budget"><strong>{money(p.daily_budget, p.currency)}</strong> per day</Row>
          <Row label="Locations">{p.targeting.locations.join(', ')}</Row>
          {p.targeting.age && <Row label="Age">{p.targeting.age}</Row>}
          {p.targeting.keywords && <Row label="Keywords">{p.targeting.keywords.join(', ')}</Row>}
          {p.creative.primary_text !== undefined ? (
            <>
              <Row label="Facebook Page / form">{p.creative.page_id} / {p.creative.lead_form_id}</Row>
              <Row label="Primary text"><span className="whitespace-pre-line">{p.creative.primary_text}</span></Row>
              <Row label="Headline">{p.creative.headline}</Row>
              {p.creative.description && <Row label="Description">{p.creative.description}</Row>}
              <Row label="How it looks">
                <div className="max-w-[360px]">
                  <AdPreview pageName={p.account?.name?.replace(/ \(Meta\)$/, '')} text={p.creative.primary_text} image={p.creative.image_url}
                             headline={p.creative.headline} description={p.creative.description} />
                </div>
              </Row>
            </>
          ) : (
            <>
              <Row label="Headlines"><ul className="list-disc pl-5">{p.creative.headlines.map((h) => <li key={h}>{h}</li>)}</ul></Row>
              <Row label="Descriptions"><ul className="list-disc pl-5">{p.creative.descriptions.map((h) => <li key={h}>{h}</li>)}</ul></Row>
              <Row label="Landing page">{p.creative.landing_page}</Row>
            </>
          )}
          <Row label="Starts as">{p.starts_as}</Row>
        </dl>
      </Card>

      {current?.provider_campaign_id && (
        <Card title="Status in the ad account">
          <p className="text-sm">Campaign ID {current.provider_campaign_id}. Last known status: <strong>{current.provider_status || 'unknown'}</strong>.</p>
          {live && (
            <p className="mt-2 text-sm">
              {live.error ? <span className="text-red-800">{live.error}</span> :
                <>Right now: <strong>{live.status}</strong>{live.delivery ? `, delivery: ${live.delivery}` : ''}{live.issues?.length ? `. Issues: ${live.issues.join('; ')}` : ''}</>}
            </p>
          )}
          <div className="mt-3 flex flex-wrap gap-2">
            <Button disabled={busy} onClick={() => run('refresh')}>Check status now</Button>
            {status === 'active' && role !== 'viewer' && <Button disabled={busy} onClick={() => run('pause', undefined, () => showSuccess('Paused'))}>Pause</Button>}
          </div>
          {role !== 'viewer' && (
            <div className="mt-5 max-w-sm border-t border-stone-100 pt-4">
              <Field label={`Change daily budget (${p.currency})`} htmlFor="nb" hint="Lowering applies now. Raising needs an owner’s approval.">
                <div className="flex gap-2">
                  <input id="nb" type="number" min="1" className={inputClass} value={budget} onChange={(e) => setBudget(e.target.value)} />
                  <Button disabled={!budget || busy} onClick={async () => {
                    try {
                      const r = await api(`${ws(wsId)}/campaigns/${draftId}/budget`, { method: 'POST', body: { daily_budget: Number(budget) } });
                      r.applied ? showSuccess('Budget updated') : showInfo(r.message);
                      setBudget('');
                      list.reload(); draft.reload();
                    } catch (e) { showError(e.message); }
                  }}>Save</Button>
                </div>
              </Field>
            </div>
          )}
        </Card>
      )}
      <p className="mt-6 text-sm"><Link className="text-coral-700 underline" to={`/w/${wsId}/campaigns`}>Back to my ads</Link></p>

      {activateOpen && (
        <Modal title="Turn on this campaign?" onClose={() => setActivateOpen(false)}>
          <p className="mb-3 text-sm text-stone-700">
            It will start spending up to <strong>{money(p.daily_budget, p.currency)} per day</strong> in {p.account.name}.
          </p>
          <Field label={`Type the campaign name to confirm: ${current.name}`} htmlFor="cn">
            <input id="cn" className={inputClass} value={confirmName} onChange={(e) => setConfirmName(e.target.value)} />
          </Field>
          <label className="mb-4 flex gap-2 text-sm"><input type="checkbox" checked={ack} onChange={(e) => setAck(e.target.checked)} /> I understand this campaign will spend money.</label>
          <div className="flex justify-end gap-2">
            <Button onClick={() => setActivateOpen(false)}>Cancel</Button>
            <Button variant="danger" disabled={busy || !ack || confirmName.trim() !== current.name.trim()}
                    onClick={() => run('activate', { confirm_name: confirmName, acknowledge_spend: ack }, () => { setActivateOpen(false); showSuccess('Campaign is on'); })}>
              Turn on and start spending
            </Button>
          </div>
        </Modal>
      )}
    </>
  );
}
