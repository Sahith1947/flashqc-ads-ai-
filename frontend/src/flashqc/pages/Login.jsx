import { useState } from 'react';
import { Navigate, useSearchParams } from 'react-router-dom';
import { useAuth } from '../auth';
import { Button, Field, inputClass } from '../ui';

export default function Login() {
  const { me, mode, signInWithPassword, sendLink } = useAuth();
  const [params] = useSearchParams();
  const next = params.get('next') || '/';
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [sent, setSent] = useState(false);
  if (me) return <Navigate to={next} replace />;

  async function submit(e) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      if (mode === 'supabase') {
        await sendLink(email.trim(), next);
        setSent(true);
      } else {
        await signInWithPassword(email.trim(), password);
      }
    } catch (err) {
      setError(mode === 'supabase' ? 'We couldn’t send a link to that email. Use the address your invite was sent to.' : err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex min-h-screen items-start justify-center bg-stone-50 px-4 pt-16 sm:pt-24">
      <div className="w-full max-w-sm">
        <p className="mb-6 text-lg font-semibold text-stone-900">FlashQC <span className="text-coral-700">Digi Ads</span></p>
        <div className="rounded-lg border border-stone-200 bg-white p-6">
          <h1 className="mb-1 text-xl font-semibold text-stone-900">Sign in</h1>
          {sent ? (
            <p className="text-sm text-stone-700">Check your inbox. We sent a sign-in link to <strong>{email}</strong>.</p>
          ) : (
            <form onSubmit={submit} noValidate>
              <p className="mb-4 text-sm text-stone-600">
                {mode === 'supabase' ? 'We’ll email you a sign-in link.' : 'Use the email your agency invited.'}
              </p>
              <Field label="Email" htmlFor="email">
                <input id="email" type="email" autoComplete="email" required className={inputClass}
                       value={email} onChange={(e) => setEmail(e.target.value)} />
              </Field>
              {mode !== 'supabase' && (
                <Field label="Password" htmlFor="password">
                  <input id="password" type="password" autoComplete="current-password" required className={inputClass}
                         value={password} onChange={(e) => setPassword(e.target.value)} />
                </Field>
              )}
              {error && <p role="alert" className="mb-3 text-sm text-red-700">{error}</p>}
              <Button variant="primary" type="submit" className="w-full" disabled={busy || !email}>
                {busy ? 'Signing in…' : mode === 'supabase' ? 'Email me a link' : 'Sign in'}
              </Button>
            </form>
          )}
        </div>
        <p className="mt-4 text-xs text-stone-600">New here? Your agency sends you an invite by email.</p>
      </div>
    </div>
  );
}
