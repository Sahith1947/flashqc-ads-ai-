import { useState } from 'react';
import { useParams } from 'react-router-dom';
import { Globe, Mail, MessageCircle, Phone, Sparkles } from 'lucide-react';
import { api, ws } from '../api';
import { useLoad } from '../useLoad';
import { Button, Callout, Card, ChipsInput, ErrorState, Field, LinkButton, Loading, PageHeader, Pill, inputClass } from '../ui';

function Scanner({ wsId, initialUrl, onDone, compact }) {
  const [url, setUrl] = useState(initialUrl || '');
  const [paste, setPaste] = useState(false);
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState(null);
  const run = async (e) => {
    e.preventDefault();
    setBusy(true);
    setErr(null);
    try {
      onDone(await api(`${ws(wsId)}/profile/scan`, { method: 'POST', body: paste ? { text } : { url } }));
    } catch (ex) {
      setErr(ex.message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <form onSubmit={run}>
      {!paste ? (
        <Field label="Your website" htmlFor="site" hint="We read your home page and a few pages it links to, like services and pricing. Nothing on your site changes.">
          <div className="flex flex-col gap-2 sm:flex-row">
            <div className="relative flex-1">
              <Globe className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-stone-400" aria-hidden="true" />
              <input id="site" className={`${inputClass} pl-9`} placeholder="yourbusiness.com" value={url} inputMode="url"
                     autoComplete="url" onChange={(e) => setUrl(e.target.value)} required />
            </div>
            <Button variant="primary" size={compact ? undefined : 'lg'} disabled={busy || !url.trim()}>
              {busy ? 'Reading your site…' : initialUrl ? 'Read again' : 'Read my website'}
            </Button>
          </div>
        </Field>
      ) : (
        <Field label="Describe your business" htmlFor="desc" hint="What you sell, who buys it, where you are, and any offer or prices.">
          <textarea id="desc" rows={5} className={inputClass} value={text} onChange={(e) => setText(e.target.value)} />
          <Button variant="primary" className="mt-3" disabled={busy || text.trim().length < 40}>{busy ? 'Reading…' : 'Use this description'}</Button>
        </Field>
      )}
      {busy && (
        <p role="status" className="-mt-2 mb-4 text-sm text-stone-600">Reading pages, working out what you do and drafting suggestions. This takes up to 30 seconds.</p>
      )}
      {err && <Callout tone="error" className="mb-4">{err}</Callout>}
      <Button type="button" variant="link" onClick={() => setPaste((p) => !p)}>
        {paste ? 'Use a website address instead' : 'No website? Describe your business instead'}
      </Button>
    </form>
  );
}

function ProfileEditor({ wsId, p, cats, onSaved }) {
  const [f, setF] = useState({ name: p.name || '', category: p.category || 'other', summary: p.summary || '', services: p.services,
    audiences: p.audiences, offers: p.offers, locations: p.locations, keywords: p.keywords });
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState(null);
  const [saved, setSaved] = useState(false);
  const set = (k) => (v) => { setSaved(false); setF((s) => ({ ...s, [k]: v?.target ? v.target.value : v })); };
  const save = async () => {
    setBusy(true);
    setErr(null);
    try {
      onSaved(await api(`${ws(wsId)}/profile`, { method: 'PUT', body: f }));
      setSaved(true);
    } catch (ex) {
      setErr(ex.message);
    } finally {
      setBusy(false);
    }
  };
  const conf = p.category_confidence;
  return (
    <Card title="What we understood" subtitle="Check this and fix anything that’s wrong. Better details give better suggestions.">
      <div className="grid gap-x-6 sm:grid-cols-2">
        <Field label="Business name" htmlFor="bn"><input id="bn" className={inputClass} value={f.name} onChange={set('name')} /></Field>
        <Field label="Type of business" htmlFor="cat"
               hint={p.category_source === 'user' ? 'You chose this.' : conf !== null && conf < 0.5 ? 'We weren’t sure. Please check.' : 'Worked out from your site.'}>
          <select id="cat" className={inputClass} value={f.category} onChange={set('category')}>
            {(cats || []).map((c) => <option key={c.id} value={c.id}>{c.label}</option>)}
          </select>
        </Field>
      </div>
      <Field label="In one sentence, what you do" htmlFor="sum">
        <textarea id="sum" rows={2} className={inputClass} value={f.summary} onChange={set('summary')} />
      </Field>
      <div className="grid gap-x-6 lg:grid-cols-2">
        <Field label="Products and services"><ChipsInput label="Products and services" value={f.services} onChange={set('services')} /></Field>
        <Field label="Offers and prices" hint="Only offers you really have. Ads use these."><ChipsInput label="Offers" value={f.offers} onChange={set('offers')} max={6} /></Field>
        <Field label="Who your customers are"><ChipsInput label="Customers" value={f.audiences} onChange={set('audiences')} max={6} /></Field>
        <Field label="Where you serve customers"><ChipsInput label="Locations" value={f.locations} onChange={set('locations')} max={8} /></Field>
      </div>
      <Field label="What people search for" hint="Used for Google Search ads."><ChipsInput label="Search phrases" value={f.keywords} onChange={set('keywords')} max={20} /></Field>
      {err && <Callout tone="error" className="mb-3">{err}</Callout>}
      <div className="flex items-center gap-3">
        <Button variant="primary" onClick={save} disabled={busy}>{busy ? 'Saving…' : 'Save changes'}</Button>
        {saved && <span role="status" className="text-sm text-green-700">Saved. Suggestions updated.</span>}
      </div>
    </Card>
  );
}

export default function Business() {
  const { wsId } = useParams();
  const { data, error, loading, reload } = useLoad(`${ws(wsId)}/profile`);
  const cats = useLoad('/fq/categories');
  const [fresh, setFresh] = useState(null);
  const p = fresh && data && fresh.updated_at >= (data.updated_at || '') ? fresh : data;
  if (loading && !data) return <><PageHeader title="My business" /><Loading /></>;
  if (error) return <><PageHeader title="My business" /><ErrorState message={error} onRetry={reload} /></>;

  const s = p.suggestions || {};
  const ready = p.status === 'ready';
  return (
    <>
      <PageHeader title="My business"
        subtitle="We use your website to suggest who to reach, what to say and how much to spend. You stay in control of every word." />

      <Card className="mb-6">
        <Scanner key={p.website_url || 'new'} wsId={wsId} initialUrl={p.website_url} compact={ready} onDone={setFresh} />
        {p.status === 'failed' && p.scan_error && <Callout tone="warn" className="mt-4" title="We couldn’t read that site">{p.scan_error}</Callout>}
      </Card>

      {ready && (
        <div className="grid gap-6 xl:grid-cols-3">
          <div className="xl:col-span-2">
            <ProfileEditor key={p.updated_at} wsId={wsId} p={p} cats={cats.data} onSaved={setFresh} />
          </div>
          <div className="space-y-6">
            <Card title="Your first ad, suggested" action={<Pill tone="coral"><Sparkles className="mr-1 h-3 w-3" aria-hidden="true" />Suggested</Pill>}>
              <dl className="space-y-3 text-sm">
                <div><dt className="text-stone-500">Goal</dt><dd className="font-medium">Get enquiries with a Facebook and Instagram lead form</dd>
                  <dd className="mt-0.5 text-stone-600">{s.goal_why}</dd></div>
                <div><dt className="text-stone-500">Offer to lead with</dt><dd className="font-medium">{s.offer}</dd></div>
                {s.budget && <div><dt className="text-stone-500">Daily budget</dt><dd className="tabular font-medium">{s.budget.currency} {Number(s.budget.daily).toLocaleString()}</dd>
                  <dd className="mt-0.5 text-stone-600">{s.budget.why}</dd></div>}
                {s.locations?.length > 0 && <div><dt className="text-stone-500">Where</dt><dd className="font-medium">{s.locations.join(', ')}</dd></div>}
              </dl>
              <LinkButton variant="primary" className="mt-5 w-full" to={`/w/${wsId}/create/meta`}>Create this ad</LinkButton>
            </Card>
            {s.checks?.length > 0 && (
              <Card title="Things we noticed">
                <ul className="space-y-3">{s.checks.map((c) => <li key={c.text}><Callout tone={c.level === 'warn' ? 'warn' : 'info'}>{c.text}</Callout></li>)}</ul>
              </Card>
            )}
            <Card title="Found on your site">
              <ul className="space-y-2 text-sm text-stone-700">
                {p.contact.phone && <li className="flex items-center gap-2"><Phone className="h-4 w-4 text-stone-400" aria-hidden="true" />{p.contact.phone}</li>}
                {p.contact.whatsapp && <li className="flex items-center gap-2"><MessageCircle className="h-4 w-4 text-stone-400" aria-hidden="true" />WhatsApp link</li>}
                {p.contact.email && <li className="flex items-center gap-2"><Mail className="h-4 w-4 text-stone-400" aria-hidden="true" />{p.contact.email}</li>}
                <li className="text-stone-500">{p.images.length} photo{p.images.length === 1 ? '' : 's'} you can use in ads</li>
              </ul>
              <p className="mt-3 text-xs text-stone-500">Read {new Date(p.scanned_at).toLocaleString()} · {p.analysis_source === 'ai' ? 'Analysed with AI' : 'Analysed with our rules'}</p>
            </Card>
          </div>
        </div>
      )}
    </>
  );
}
