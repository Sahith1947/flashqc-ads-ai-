import { useEffect, useMemo, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { api, ws } from '../api';
import { useLoad } from '../useLoad';
import { Button, Card, ErrorState, Field, Loading, PageHeader, inputClass } from '../ui';

const STEPS = ['Platform', 'Basics', 'Ad'];
const EVENTS = {
  meta: [['lead', 'Form submitted (lead)'], ['contact', 'Contact request'], ['quote', 'Quote request']],
  google: [['lead', 'Lead form or enquiry'], ['purchase', 'Purchase'], ['call', 'Phone call']],
};

export function LocationPicker({ wsId, provider, value, onChange }) {
  const [q, setQ] = useState('');
  const [results, setResults] = useState([]);
  const [error, setError] = useState(null);
  useEffect(() => {
    if (q.trim().length < 2) return undefined;
    const t = setTimeout(() => {
      api(`${ws(wsId)}/locations?provider=${provider}&q=${encodeURIComponent(q.trim())}`)
        .then((r) => { setResults(r); setError(null); })
        .catch((e) => setError(e.message));
    }, 300);
    return () => clearTimeout(t);
  }, [q, wsId, provider]);
  return (
    <div>
      <input aria-label="Search countries, regions or cities" className={inputClass} placeholder="Search a country, region or city"
             value={q} onChange={(e) => { setQ(e.target.value); if (e.target.value.trim().length < 2) setResults([]); }} />
      {error && <p className="mt-1 text-xs text-red-700">{error}</p>}
      {results.length > 0 && (
        <ul className="mt-1 max-h-48 overflow-y-auto rounded-md border border-stone-200 bg-white text-sm">
          {results.map((r) => (
            <li key={r.id}>
              <button type="button" className="w-full px-3 py-2 text-left hover:bg-stone-50"
                      onClick={() => { if (!value.some((v) => v.id === r.id)) onChange([...value, r]); setQ(''); setResults([]); }}>
                {r.name} <span className="text-xs text-stone-500">({r.type})</span>
              </button>
            </li>
          ))}
        </ul>
      )}
      <ul className="mt-2 flex flex-wrap gap-2">
        {value.map((v) => (
          <li key={v.id} className="flex items-center gap-1 rounded border border-stone-300 bg-stone-50 px-2 py-1 text-xs">
            {v.name}
            <button type="button" aria-label={`Remove ${v.name}`} className="px-1 text-stone-600" onClick={() => onChange(value.filter((x) => x.id !== v.id))}>×</button>
          </li>
        ))}
      </ul>
    </div>
  );
}

function Lines({ label, hint, value, onChange, max }) {
  return (
    <Field label={label} hint={hint} htmlFor={label}>
      <textarea id={label} rows={Math.max(3, value.length + 1)} className={inputClass} value={value.join('\n')}
                onChange={(e) => onChange(e.target.value.split('\n'))} />
      {max && value.some((v) => v.length > max) && <p className="mt-1 text-xs text-red-700">Some lines are over {max} characters.</p>}
    </Field>
  );
}

export default function CampaignNew() {
  const { wsId, provider: preset } = useParams();
  const navigate = useNavigate();
  const conns = useLoad(`${ws(wsId)}/connections`);
  const [step, setStep] = useState(preset ? 1 : 0);
  const [f, setF] = useState({
    provider: preset || '', name: '', goal: 'leads', offer: '', business: '', conversion_event: 'lead', daily_budget: 20, locations: [],
    page_id: '', lead_form_id: '', primary_text: '', headline: '', description: '', image_url: '',
    keywords: [''], headlines: [''], descriptions: [''], landing_page: '',
  });
  const set = (k) => (v) => setF((s) => ({ ...s, [k]: v && v.target ? v.target.value : v }));
  const [err, setErr] = useState(null);
  const [busy, setBusy] = useState(false);
  const pages = useLoad(f.provider === 'meta' && step === 2 ? `${ws(wsId)}/meta/pages` : null);
  const forms = useLoad(f.provider === 'meta' && f.page_id ? `${ws(wsId)}/meta/pages/${f.page_id}/forms` : null);
  const connected = useMemo(() => (conns.data || []).filter((c) => c.status === 'connected'), [conns.data]);
  const currency = connected.find((c) => c.provider === f.provider)?.currency;

  async function generate() {
    setBusy(true);
    setErr(null);
    try {
      const r = await api(`${ws(wsId)}/campaigns/copy`, { method: 'POST',
        body: { provider: f.provider, business: f.business || f.name, offer: f.offer, market: f.locations.map((l) => l.name).join(', ') } });
      if (f.provider === 'meta') setF((s) => ({ ...s, primary_text: r.primary_text, headline: r.headline, description: r.description }));
      else setF((s) => ({ ...s, headlines: r.headlines, descriptions: r.descriptions,
        keywords: r.keywords?.length ? r.keywords : s.keywords }));
    } catch (e) { setErr(e.message); } finally { setBusy(false); }
  }

  function payload() {
    const clean = (a) => a.map((x) => x.trim()).filter(Boolean);
    const base = { provider: f.provider, name: f.name.trim(), goal: f.provider === 'meta' ? 'leads' : f.goal, offer: f.offer.trim(),
                   conversion_event: f.conversion_event, daily_budget: Number(f.daily_budget), locations: f.locations };
    if (f.provider === 'meta') {
      return { ...base, page_id: f.page_id || null, lead_form_id: f.lead_form_id || null, primary_text: f.primary_text || null,
               headline: f.headline || null, description: f.description || null, image_url: f.image_url || null };
    }
    return { ...base, keywords: clean(f.keywords).map((text) => ({ text, match: 'PHRASE' })), headlines: clean(f.headlines),
             descriptions: clean(f.descriptions), landing_page: f.landing_page || null };
  }

  async function save() {
    setBusy(true);
    setErr(null);
    try {
      const d = await api(`${ws(wsId)}/campaigns`, { method: 'POST', body: payload() });
      navigate(`/w/${wsId}/campaigns/${d.id}`);
    } catch (e) { setErr(e.message); setBusy(false); }
  }

  if (conns.loading) return <Loading />;
  if (conns.error) return <ErrorState message={conns.error} onRetry={conns.reload} />;
  if (!connected.length) return <ErrorState message="Connect a Meta or Google Ads account first (Connections tab)." />;

  const canNext = [
    !!f.provider,
    f.name.trim().length >= 3 && f.offer.trim().length >= 3 && f.locations.length > 0 && Number(f.daily_budget) > 0,
  ][step];

  return (
    <>
      <PageHeader title="New campaign" subtitle={`Step ${step + 1} of ${STEPS.length}: ${STEPS[step]}`} />
      <ol className="mb-6 flex gap-2 text-xs" aria-label="Progress">
        {STEPS.map((s, i) => (
          <li key={s} className={`flex-1 border-t-4 pt-1 ${i <= step ? 'border-coral-600 text-stone-900' : 'border-stone-200 text-stone-500'}`}>{s}</li>
        ))}
      </ol>
      <Card>
        {step === 0 && (
          <fieldset>
            <legend className="mb-3 text-sm font-medium">Where should this run?</legend>
            {[['meta', 'Meta lead ad', 'People fill in a short form on Facebook or Instagram. Best for enquiries and bookings.'],
              ['google', 'Google Search', 'Your ad shows when people search for what you offer. Best when people already look for it.']].map(([p, t, d]) => {
              const ok = connected.some((c) => c.provider === p);
              return (
                <label key={p} className={`mb-2 flex gap-3 rounded-md border p-3 ${ok ? 'cursor-pointer border-stone-300' : 'border-stone-200 bg-stone-50 text-stone-500'}`}>
                  <input type="radio" name="provider" disabled={!ok} checked={f.provider === p}
                         onChange={() => setF((s) => ({ ...s, provider: p, conversion_event: 'lead' }))} className="mt-1" />
                  <span><span className="block font-medium text-stone-900">{t}</span><span className="block text-sm">{ok ? d : 'Connect this platform first.'}</span></span>
                </label>
              );
            })}
          </fieldset>
        )}
        {step === 1 && (
          <div className="max-w-xl">
            <Field label="Campaign name" htmlFor="name"><input id="name" className={inputClass} value={f.name} onChange={set('name')} /></Field>
            <Field label="Business name" htmlFor="biz" hint="Used to draft your ad text."><input id="biz" className={inputClass} value={f.business} onChange={set('business')} /></Field>
            <Field label="Offer" htmlFor="offer" hint="What people get, in plain words. Example: Free 20-minute consultation.">
              <input id="offer" className={inputClass} value={f.offer} onChange={set('offer')} />
            </Field>
            {f.provider === 'google' && (
              <Field label="Goal" htmlFor="goal">
                <select id="goal" className={inputClass} value={f.goal} onChange={set('goal')}>
                  <option value="leads">Get leads</option><option value="sales">Get sales</option>
                </select>
              </Field>
            )}
            <Field label="What counts as a result?" htmlFor="ev">
              <select id="ev" className={inputClass} value={f.conversion_event} onChange={set('conversion_event')}>
                {EVENTS[f.provider].map(([v, l]) => <option key={v} value={v}>{l}</option>)}
              </select>
            </Field>
            <Field label="Market" hint="Locations come from the platform, so anything it can target, at home or abroad, is available.">
              <LocationPicker wsId={wsId} provider={f.provider} value={f.locations} onChange={set('locations')} />
            </Field>
            <Field label={`Daily budget (${currency})`} htmlFor="budget" hint="The most this campaign may spend per day once an owner turns it on.">
              <input id="budget" type="number" min="1" step="1" inputMode="decimal" className={inputClass} value={f.daily_budget} onChange={set('daily_budget')} />
            </Field>
          </div>
        )}
        {step === 2 && f.provider === 'meta' && (
          <div className="max-w-xl">
            <Field label="Facebook Page" htmlFor="page">
              {pages.loading ? <Loading label="Loading Pages…" /> : pages.error ? <ErrorState message={pages.error} /> : (
                <select id="page" className={inputClass} value={f.page_id} onChange={(e) => setF((s) => ({ ...s, page_id: e.target.value, lead_form_id: '' }))}>
                  <option value="">Choose a Page</option>
                  {(pages.data || []).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                </select>)}
            </Field>
            <Field label="Lead form" htmlFor="form" hint="Create forms in Meta’s Instant Forms; active ones appear here.">
              <select id="form" className={inputClass} value={f.lead_form_id} onChange={set('lead_form_id')} disabled={!f.page_id}>
                <option value="">{f.page_id ? 'Choose a form' : 'Choose a Page first'}</option>
                {(forms.data || []).map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
              </select>
            </Field>
            <Field label="Image URL" htmlFor="img" hint="A public https link to a square or 4:5 image.">
              <input id="img" type="url" className={inputClass} value={f.image_url} onChange={set('image_url')} />
            </Field>
            <div className="mb-4"><Button onClick={generate} disabled={busy}>{busy ? 'Writing…' : 'Draft the ad text for me'}</Button></div>
            <Field label="Primary text" htmlFor="pt"><textarea id="pt" rows={4} className={inputClass} value={f.primary_text} onChange={set('primary_text')} /></Field>
            <Field label={`Headline (${f.headline.length}/40)`} htmlFor="hl"><input id="hl" maxLength={40} className={inputClass} value={f.headline} onChange={set('headline')} /></Field>
            <Field label={`Description (${f.description.length}/60, optional)`} htmlFor="ds"><input id="ds" maxLength={60} className={inputClass} value={f.description} onChange={set('description')} /></Field>
          </div>
        )}
        {step === 2 && f.provider === 'google' && (
          <div className="max-w-xl">
            <Field label="Landing page" htmlFor="lp" hint="Where people go after clicking.">
              <input id="lp" type="url" className={inputClass} value={f.landing_page} onChange={set('landing_page')} />
            </Field>
            <div className="mb-4"><Button onClick={generate} disabled={busy}>{busy ? 'Writing…' : 'Draft headlines and descriptions'}</Button></div>
            <Lines label="Keywords" hint="One per line. At least 3. Phrase match." value={f.keywords} onChange={set('keywords')} />
            <Lines label="Headlines" hint="One per line, 3 to 15, up to 30 characters each." value={f.headlines} onChange={set('headlines')} max={30} />
            <Lines label="Descriptions" hint="One per line, 2 to 4, up to 90 characters each." value={f.descriptions} onChange={set('descriptions')} max={90} />
          </div>
        )}
        {err && <p role="alert" className="mt-3 text-sm text-red-700">{err}</p>}
        <div className="mt-6 flex justify-between gap-2 border-t border-stone-100 pt-4">
          <Button onClick={() => (step ? setStep(step - 1) : navigate(`/w/${wsId}/campaigns`))}>{step ? 'Back' : 'Cancel'}</Button>
          {step < 2 ? (
            <Button variant="primary" disabled={!canNext} onClick={() => setStep(step + 1)}>Continue</Button>
          ) : (
            <Button variant="primary" disabled={busy} onClick={save}>{busy ? 'Saving…' : 'Save and review'}</Button>
          )}
        </div>
      </Card>
    </>
  );
}
