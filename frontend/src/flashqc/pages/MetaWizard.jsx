import { useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { Check, Sparkles } from 'lucide-react';
import { api, ws } from '../api';
import { money } from '../format';
import { useLoad } from '../useLoad';
import AdPreview from '../AdPreview';
import { LocationPicker } from './CampaignNew';
import { Button, Callout, Card, ChipsInput, Counter, Empty, ErrorState, Field, LinkButton, Loading, PageHeader, Pill, Steps, Term, inputClass } from '../ui';

const STEPS = ['Offer', 'Who sees it', 'Budget', 'Your ad', 'Lead form', 'Check'];
const AGES = [18, 21, 25, 30, 35, 45];

function Choice({ checked, onSelect, children, name }) {
  return (
    <label className={`block cursor-pointer rounded-lg border p-4 transition-colors ${checked ? 'border-coral-600 bg-coral-50/40 ring-1 ring-coral-600' : 'border-stone-200 hover:border-stone-300'}`}>
      <input type="radio" name={name} className="sr-only" checked={checked} onChange={onSelect} />
      {children}
    </label>
  );
}

function SuggestedLocations({ wsId, names, value, onChange }) {
  const [busy, setBusy] = useState(null);
  const [miss, setMiss] = useState(null);
  const add = async (n) => {
    setBusy(n);
    setMiss(null);
    try {
      const r = await api(`${ws(wsId)}/locations?provider=meta&q=${encodeURIComponent(n)}`);
      if (r[0] && !value.some((v) => v.id === r[0].id)) onChange([...value, r[0]]);
      if (!r[0]) setMiss(n);
    } finally {
      setBusy(null);
    }
  };
  if (!names.length) return null;
  return (
    <div className="mb-3">
      <p className="mb-1.5 text-xs text-stone-500">From your website:</p>
      <div className="flex flex-wrap gap-2">
        {names.map((n) => (
          <Button key={n} type="button" size="sm" onClick={() => add(n)} disabled={busy === n}>+ {n}</Button>
        ))}
      </div>
      {miss && <p className="mt-1 text-xs text-stone-600">Meta has no place called “{miss}”. Search for it below.</p>}
    </div>
  );
}

function FormStep({ wsId, f, set, s, profile }) {
  const pages = useLoad(`${ws(wsId)}/meta/pages`);
  const forms = useLoad(f.page_id ? `${ws(wsId)}/meta/pages/${f.page_id}/forms` : null);
  const [making, setMaking] = useState(false);
  const [q, setQ] = useState(s.form_questions || ['Full name', 'Phone number']);
  const origin = profile.website_url ? new URL(profile.website_url).origin : '';
  const [privacy, setPrivacy] = useState(origin ? `${origin}/privacy` : '');
  const [err, setErr] = useState(null);
  const [busy, setBusy] = useState(false);
  const create = async () => {
    setBusy(true);
    setErr(null);
    try {
      const form = await api(`${ws(wsId)}/meta/pages/${f.page_id}/forms`, { method: 'POST',
        body: { name: `${f.name} form`.slice(0, 100), questions: q, privacy_url: privacy } });
      forms.reload();
      set('lead_form_id')(form.id);
      setMaking(false);
    } catch (e) {
      setErr(e.message);
    } finally {
      setBusy(false);
    }
  };
  if (pages.loading && !pages.data) return <Loading label="Loading your Facebook Pages…" />;
  if (pages.error) return <ErrorState message={pages.error} onRetry={pages.reload} />;
  return (
    <>
      <Field label="Facebook Page" htmlFor="page" hint="Your ad runs under this Page’s name.">
        <select id="page" className={inputClass} value={f.page_id}
                onChange={(e) => { set('page_id')(e.target.value); set('page_name')(e.target.selectedOptions[0]?.text || ''); set('lead_form_id')(''); }}>
          <option value="">Choose a Page</option>
          {pages.data.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
        </select>
      </Field>
      {f.page_id && (
        <Field label={<Term k="lead_form">Lead form</Term>} htmlFor="form">
          {!making ? (
            <>
              <select id="form" className={inputClass} value={f.lead_form_id} onChange={set('lead_form_id')}>
                <option value="">Choose a form</option>
                {(forms.data || []).map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
              </select>
              <Button type="button" variant="link" className="mt-2" onClick={() => setMaking(true)}>Create a new form for me</Button>
            </>
          ) : (
            <div className="rounded-lg border border-stone-200 p-4">
              <p className="mb-3 text-sm text-stone-700">We’ll create this form on your Page. Short forms get more replies; these questions suit your type of business.</p>
              <Field label="Questions"><ChipsInput label="Form questions" value={q} onChange={setQ} max={8} /></Field>
              <Field label="Link to your privacy policy" htmlFor="priv" hint="Meta requires one. It tells people how you’ll use their details.">
                <input id="priv" className={inputClass} value={privacy} onChange={(e) => setPrivacy(e.target.value)} placeholder="https://yourbusiness.com/privacy" />
              </Field>
              {err && <Callout tone="error" className="mb-3">{err}</Callout>}
              <div className="flex gap-2">
                <Button type="button" variant="primary" onClick={create} disabled={busy || !q.length || !privacy}>{busy ? 'Creating…' : 'Create form'}</Button>
                <Button type="button" variant="ghost" onClick={() => setMaking(false)}>Cancel</Button>
              </div>
            </div>
          )}
        </Field>
      )}
    </>
  );
}

function Wizard({ wsId, profile, conn }) {
  const navigate = useNavigate();
  const s = profile.suggestions || {};
  const copy = s.copy || [];
  const special = s.special_ad_category;
  const [step, setStep] = useState(0);
  const [pick, setPick] = useState(copy.length ? 0 : null);
  const [f, setF] = useState({
    name: s.campaign_name || '', offer: s.offer || '', locations: [], age_min: s.age_min || 18,
    daily_budget: s.budget?.daily || 10, primary_text: copy[0]?.primary_text || '', headline: copy[0]?.headline || '',
    description: copy[0]?.description || '', image_url: s.images?.[0] || '', page_id: '', page_name: '', lead_form_id: '',
  });
  const [err, setErr] = useState(null);
  const [busy, setBusy] = useState(false);
  const set = (k) => (v) => setF((x) => ({ ...x, [k]: v?.target ? v.target.value : v }));
  const cur = conn.currency || s.budget?.currency || 'USD';
  const choosePick = (i) => { setPick(i); setF((x) => ({ ...x, primary_text: copy[i].primary_text, headline: copy[i].headline, description: copy[i].description })); };

  const ok = [
    f.name.trim().length >= 3 && f.offer.trim().length >= 3,
    f.locations.length > 0,
    Number(f.daily_budget) > 0,
    f.primary_text.trim() && f.headline.trim() && f.headline.length <= 40 && f.description.length <= 60 && /^https:\/\//.test(f.image_url),
    !!(f.page_id && f.lead_form_id),
    true,
  ];
  const save = async () => {
    setBusy(true);
    setErr(null);
    try {
      const d = await api(`${ws(wsId)}/campaigns`, { method: 'POST', body: {
        provider: 'meta', name: f.name.trim(), goal: 'leads', offer: f.offer.trim(), conversion_event: 'lead',
        daily_budget: Number(f.daily_budget), locations: f.locations, age_min: special ? 18 : Number(f.age_min),
        page_id: f.page_id, lead_form_id: f.lead_form_id, primary_text: f.primary_text.trim(), headline: f.headline.trim(),
        description: f.description.trim() || null, image_url: f.image_url, special_ad_categories: special ? [special] : [] } });
      navigate(`/w/${wsId}/campaigns/${d.id}`);
    } catch (e) {
      setErr(e.message);
      setBusy(false);
    }
  };
  const budgets = [...new Set([s.budget?.daily, Math.round((s.budget?.daily || 10) / 2), (s.budget?.daily || 10) * 2].filter(Boolean))].sort((a, b) => a - b);

  return (
    <>
      <PageHeader eyebrow={`Step ${step + 1} of ${STEPS.length}`} title="Get enquiries on Facebook and Instagram"
        subtitle="We filled in suggestions from your website. Change anything you like." />
      <div className="mb-8"><Steps steps={STEPS} current={step} onSelect={setStep} /></div>
      <div className="grid gap-8 lg:grid-cols-5">
        <div className="lg:col-span-3">
          <Card>
            {step === 0 && (
              <>
                <h2 className="mb-4 text-lg font-semibold">What are you offering?</h2>
                <Field label="Offer" htmlFor="offer" hint="A clear reason to get in touch works best: a free consultation, a starting price, a first-visit discount.">
                  <input id="offer" className={inputClass} value={f.offer} onChange={set('offer')} />
                </Field>
                {profile.offers?.length > 1 && (
                  <div className="-mt-2 mb-5 flex flex-wrap gap-2">
                    {profile.offers.map((o) => <Button key={o} type="button" size="sm" variant={f.offer === o ? 'primary' : 'secondary'} onClick={() => set('offer')(o)}>{o.length > 48 ? `${o.slice(0, 48)}…` : o}</Button>)}
                  </div>
                )}
                <Field label="Name for this ad" htmlFor="cname" hint="Only you see this, in your reports.">
                  <input id="cname" className={inputClass} value={f.name} onChange={set('name')} />
                </Field>
              </>
            )}
            {step === 1 && (
              <>
                <h2 className="mb-1 text-lg font-semibold">Who should see it?</h2>
                <p className="mb-5 text-sm text-stone-600">Pick where your customers are. Meta then finds the people in that area most likely to reply (<Term k="advantage_audience">automatic audience</Term>). That works better for new advertisers than guessing interests.</p>
                {special && <Callout tone="warn" className="mb-5" title={`${s.category_label}: special ad category`}>{s.checks?.find((c) => c.level === 'warn')?.text}</Callout>}
                <Field label="Locations">
                  <SuggestedLocations wsId={wsId} names={s.locations || []} value={f.locations} onChange={set('locations')} />
                  <LocationPicker wsId={wsId} provider="meta" value={f.locations} onChange={set('locations')} />
                </Field>
                <Field label="Youngest age to reach" htmlFor="age" hint={special ? 'Meta requires special-category ads to reach all adults, so this is fixed at 18.' : 'A starting point. Meta may show the ad to people outside it if they’re likely to reply.'}>
                  <select id="age" className={inputClass} value={special ? 18 : f.age_min} disabled={!!special} onChange={set('age_min')}>
                    {AGES.map((a) => <option key={a} value={a}>{a}+</option>)}
                  </select>
                </Field>
                {profile.audiences?.length > 0 && (
                  <div className="rounded-lg bg-stone-50 p-4 text-sm">
                    <p className="font-medium text-stone-900">Your ad is written for:</p>
                    <ul className="mt-1 list-disc pl-5 text-stone-700">{profile.audiences.map((a) => <li key={a}>{a}</li>)}</ul>
                  </div>
                )}
              </>
            )}
            {step === 2 && (
              <>
                <h2 className="mb-1 text-lg font-semibold">How much per day?</h2>
                <p className="mb-5 text-sm text-stone-600">You can change or stop this at any time. Raising it later needs an owner’s approval.</p>
                <div className="mb-4 flex flex-wrap gap-2">
                  {budgets.map((b) => (
                    <Button key={b} type="button" variant={Number(f.daily_budget) === b ? 'primary' : 'secondary'} onClick={() => set('daily_budget')(b)}>
                      {money(b, cur)}{b === s.budget?.daily && <span className="text-xs opacity-80">· suggested</span>}
                    </Button>
                  ))}
                </div>
                <Field label={<Term k="daily_budget">Daily budget ({cur})</Term>} htmlFor="budget">
                  <input id="budget" type="number" min="1" step="any" inputMode="decimal" className={`${inputClass} tabular max-w-[12rem]`} value={f.daily_budget} onChange={set('daily_budget')} />
                </Field>
                <dl className="grid grid-cols-2 gap-3 text-sm">
                  <div className="rounded-lg bg-stone-50 p-3"><dt className="text-stone-500">About per week</dt><dd className="tabular mt-0.5 text-lg font-semibold">{money(f.daily_budget * 7, cur)}</dd></div>
                  <div className="rounded-lg bg-stone-50 p-3"><dt className="text-stone-500">About per month</dt><dd className="tabular mt-0.5 text-lg font-semibold">{money(f.daily_budget * 30.4, cur)}</dd></div>
                </dl>
                {s.budget?.why && <Callout className="mt-4" tone="info">{s.budget.why}{s.budget.expect?.leads_per_week_low && Number(f.daily_budget) === s.budget.daily &&
                  ` Similar businesses would get roughly ${s.budget.expect.leads_per_week_low} to ${s.budget.expect.leads_per_week_high} leads a week at this budget, once the ad has settled in. That’s a guide, not a promise.`}</Callout>}
              </>
            )}
            {step === 3 && (
              <>
                <h2 className="mb-1 text-lg font-semibold">Write your ad</h2>
                <p className="mb-4 text-sm text-stone-600">Pick a starting point, then edit the words.</p>
                {copy.length > 0 && (
                  <fieldset className="mb-6">
                    <legend className="mb-2 flex items-center gap-2 text-sm font-medium">
                      Suggestions <Pill tone="coral"><Sparkles className="mr-1 h-3 w-3" aria-hidden="true" />{s.copy_source === 'ai' ? 'Written by AI' : 'From your website'}</Pill>
                    </legend>
                    <div className="grid gap-2">
                      {copy.map((c, i) => (
                        <Choice key={c.angle} name="copy" checked={pick === i} onSelect={() => choosePick(i)}>
                          <p className="text-xs font-medium text-coral-700">{c.angle}</p>
                          <p className="mt-1 line-clamp-2 text-sm text-stone-800">{c.primary_text}</p>
                        </Choice>
                      ))}
                    </div>
                  </fieldset>
                )}
                <Field label="Main text" htmlFor="pt" aside={<Counter value={f.primary_text} max={300} />} hint="The first 125 characters show before “See more”.">
                  <textarea id="pt" rows={4} className={inputClass} value={f.primary_text} onChange={set('primary_text')} />
                </Field>
                <div className="grid gap-x-4 sm:grid-cols-2">
                  <Field label="Headline" htmlFor="hl" aside={<Counter value={f.headline} max={40} />}><input id="hl" className={inputClass} value={f.headline} onChange={set('headline')} /></Field>
                  <Field label="Description" htmlFor="ds" aside={<Counter value={f.description} max={60} />}><input id="ds" className={inputClass} value={f.description} onChange={set('description')} /></Field>
                </div>
                <Field label="Image" htmlFor="img" hint="Use a real photo of your work, place or team. 1200×628 pixels or larger.">
                  {s.images?.length > 0 && (
                    <div className="mb-3 grid grid-cols-3 gap-2">
                      {s.images.map((src) => (
                        <button key={src} type="button" onClick={() => set('image_url')(src)} aria-pressed={f.image_url === src}
                                className={`relative aspect-[1.91/1] overflow-hidden rounded-lg border bg-stone-100 ${f.image_url === src ? 'border-coral-600 ring-2 ring-coral-600' : 'border-stone-200'}`}>
                          <img src={src} alt="" className="h-full w-full object-cover" onError={(e) => { e.currentTarget.style.visibility = 'hidden'; }} />
                          <span className="absolute inset-x-0 bottom-0 truncate bg-white/90 px-1.5 py-0.5 text-left text-[11px] text-stone-600">{src.split('/').pop()}</span>
                          {f.image_url === src && <Check className="absolute right-1.5 top-1.5 h-4 w-4 rounded-full bg-coral-600 p-0.5 text-white" aria-hidden="true" />}
                        </button>
                      ))}
                    </div>
                  )}
                  <input id="img" className={inputClass} value={f.image_url} onChange={set('image_url')} placeholder="https://… link to an image" />
                </Field>
              </>
            )}
            {step === 4 && (
              <>
                <h2 className="mb-1 text-lg font-semibold">Where people send their details</h2>
                <p className="mb-5 text-sm text-stone-600">Choose your Facebook Page and the form people fill in.</p>
                <FormStep wsId={wsId} f={f} set={set} s={s} profile={profile} />
              </>
            )}
            {step === 5 && (
              <>
                <h2 className="mb-4 text-lg font-semibold">Check everything</h2>
                <dl className="divide-y divide-stone-100 text-sm">
                  {[['Ad account', `${conn.account_name} (${cur})`], ['Offer', f.offer], ['Where', f.locations.map((l) => l.name).join(', ')],
                    ['Ages', `${special ? 18 : f.age_min}+, chosen automatically by Meta within your area`],
                    ['Daily budget', `${money(f.daily_budget, cur)} (about ${money(f.daily_budget * 30.4, cur)} a month)`],
                    ['Page', f.page_name || f.page_id], ...(special ? [['Special category', special.charAt(0) + special.slice(1).toLowerCase()]] : [])].map(([k, v]) => (
                    <div key={k} className="grid grid-cols-3 gap-4 py-2.5"><dt className="text-stone-500">{k}</dt><dd className="col-span-2 text-stone-900">{v}</dd></div>
                  ))}
                </dl>
                <Callout tone="good" className="mt-5" title="Nothing spends yet">
                  Next you’ll see exactly what we’ll create. It’s created <Term k="paused">paused</Term>; an owner switches it on separately.
                </Callout>
                {err && <Callout tone="error" className="mt-4">{err}</Callout>}
              </>
            )}
            <div className="mt-6 flex items-center justify-between border-t border-stone-100 pt-5">
              <Button type="button" variant="ghost" onClick={() => setStep((x) => x - 1)} disabled={step === 0}>Back</Button>
              {step < STEPS.length - 1 ? (
                <Button type="button" variant="primary" onClick={() => setStep((x) => x + 1)} disabled={!ok[step]}>Continue</Button>
              ) : (
                <Button type="button" variant="primary" onClick={save} disabled={busy || !ok.every(Boolean)}>{busy ? 'Saving…' : 'Save and review'}</Button>
              )}
            </div>
          </Card>
        </div>
        <aside className="lg:col-span-2">
          <div className="lg:sticky lg:top-8">
            <p className="mb-3 text-sm font-medium text-stone-700">Preview</p>
            <AdPreview pageName={f.page_name || profile.name} text={f.primary_text} image={f.image_url} headline={f.headline} description={f.description} />
            <p className="mt-3 text-center text-xs text-stone-500">Roughly how it looks in a feed. Facebook and Instagram may lay it out a little differently.</p>
          </div>
        </aside>
      </div>
    </>
  );
}

export default function MetaWizard() {
  const { wsId } = useParams();
  const profile = useLoad(`${ws(wsId)}/profile`);
  const conns = useLoad(`${ws(wsId)}/connections`);
  if ((profile.loading && !profile.data) || (conns.loading && !conns.data)) return <Loading />;
  if (profile.error || conns.error) return <ErrorState message={profile.error || conns.error} onRetry={() => { profile.reload(); conns.reload(); }} />;
  const conn = conns.data.find((c) => c.provider === 'meta' && c.status === 'connected');
  if (!conn) {
    return (
      <><PageHeader title="Get enquiries on Facebook and Instagram" />
        <Empty title="Connect your Meta ad account first" action={<LinkButton variant="primary" to={`/w/${wsId}/connections`}>Connect Meta</LinkButton>}>
          You’ll approve access on Facebook. Connecting doesn’t change anything in your account.
        </Empty></>
    );
  }
  if (profile.data.status !== 'ready') {
    return (
      <><PageHeader title="Get enquiries on Facebook and Instagram" />
        <Empty icon={Sparkles} title="Start with your website" action={<LinkButton variant="primary" to={`/w/${wsId}/business`}>Add your website</LinkButton>}>
          We read it and fill in this ad for you: the offer, where to show it, a budget and the words. It takes about 30 seconds.
        </Empty></>
    );
  }
  return <Wizard key={profile.data.updated_at} wsId={wsId} profile={profile.data} conn={conn} />;
}
