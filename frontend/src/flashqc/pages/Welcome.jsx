import { useState } from 'react';
import { Navigate, useNavigate } from 'react-router-dom';
import { Globe, Megaphone, Store } from 'lucide-react';
import { api } from '../api';
import { useAuth } from '../auth';
import { Logo } from '../Brand';
import { Button, Field, inputClass } from '../ui';

const NEXT = [
  [Store, 'Tell us about your business', 'Paste your website and we fill in the details.'],
  [Globe, 'Connect your Facebook ad account', 'Takes a minute. You stay in control of spending.'],
  [Megaphone, 'Create your first ad', 'We draft it. It starts paused until you turn it on.'],
];

// First run for someone who signed up on their own.
export default function Welcome() {
  const { me, refresh } = useAuth();
  const navigate = useNavigate();
  const [name, setName] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  if (me.workspaces.length && !me.is_agency_admin) return <Navigate to={`/w/${me.workspaces[0].id}`} replace />;

  async function submit(e) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const ws = await api('/fq/onboarding/workspace', { method: 'POST', body: { name: name.trim() } });
      await refresh();
      navigate(`/w/${ws.id}/business`, { replace: true });
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  }

  const first = (me.user.name || '').split(' ')[0];
  return (
    <div className="min-h-screen bg-canvas px-5 py-8 sm:px-10">
      <Logo className="text-lg" />
      <div className="mx-auto mt-12 max-w-lg sm:mt-20">
        <p className="text-sm font-medium text-coral-700">Welcome{first ? `, ${first}` : ''}</p>
        <h1 className="mt-1 text-3xl font-semibold tracking-tight text-stone-900">What’s your business called?</h1>
        <p className="mt-2 text-[15px] text-stone-600">This is how it shows in your dashboard. You can change it later.</p>
        {me.self_signup || me.is_agency_admin ? (
          <form onSubmit={submit} className="mt-8 rounded-xl border border-stone-200 bg-white p-6 shadow-card" noValidate>
            <Field label="Business name" htmlFor="biz" error={error}>
              <input id="biz" className={inputClass} placeholder="e.g. Sunrise Dental" autoFocus maxLength={80}
                     value={name} onChange={(e) => setName(e.target.value)} />
            </Field>
            <Button variant="primary" size="lg" type="submit" className="w-full" disabled={busy || name.trim().length < 2}>
              {busy ? 'Setting up…' : 'Continue'}
            </Button>
            <p className="mt-3 text-center text-xs text-stone-500">You start on the Free plan. No card needed.</p>
          </form>
        ) : (
          <p className="mt-8 rounded-xl border border-stone-200 bg-white p-6 text-[15px] text-stone-700 shadow-card">
            Your agency adds your business for you. Ask them to send an invite, then open the link in the email.
          </p>
        )}
        <ol className="mt-10 space-y-4">
          {NEXT.map(([Icon, t, d], i) => (
            <li key={t} className="flex gap-4">
              <span className="flex h-9 w-9 flex-none items-center justify-center rounded-full bg-white text-stone-700 ring-1 ring-stone-200">
                {Icon && <Icon className="h-4 w-4" aria-hidden="true" />}
              </span>
              <div>
                <p className="text-sm font-medium text-stone-900">{i + 1}. {t}</p>
                <p className="text-sm text-stone-600">{d}</p>
              </div>
            </li>
          ))}
        </ol>
      </div>
    </div>
  );
}
