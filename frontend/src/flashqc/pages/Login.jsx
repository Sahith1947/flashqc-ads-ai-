import { useState } from 'react';
import { Link, Navigate, useSearchParams } from 'react-router-dom';
import { useAuth } from '../auth';
import { useLoad } from '../useLoad';
import { Button, Field, inputClass } from '../ui';
import AuthShell, { Divider, GoogleButton } from './AuthShell';
import { useGoogle } from '../useGoogle';

export default function Login() {
  const { me, mode, signInWithPassword, sendLink } = useAuth();
  const { data: cfg } = useLoad('/fq/auth-config');
  const [params] = useSearchParams();
  const next = params.get('next') || '/';
  const [google, googleBusy] = useGoogle(next);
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
      setError(mode === 'supabase' ? 'We couldn’t send a link to that email. Check it, or create an account.' : err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthShell>
      <h1 className="text-2xl font-semibold tracking-tight text-stone-900">Welcome back</h1>
      <p className="mt-1 text-[15px] text-stone-600">Sign in to see your ads and results.</p>
      {sent ? (
        <div className="mt-6 rounded-xl border border-stone-200 bg-white p-5 text-[15px] text-stone-700 shadow-card">
          Check your inbox. We sent a sign-in link to <strong>{email}</strong>.
        </div>
      ) : (
        <>
          <div className="mt-6"><GoogleButton onClick={google} busy={googleBusy} /></div>
          <Divider />
          <form onSubmit={submit} noValidate>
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
            <Button variant="primary" size="lg" type="submit" className="w-full" disabled={busy || !email}>
              {busy ? 'Signing in…' : mode === 'supabase' ? 'Email me a sign-in link' : 'Sign in'}
            </Button>
          </form>
        </>
      )}
      <p className="mt-6 text-sm text-stone-600">
        {cfg?.self_signup
          ? <>New here? <Link to="/signup" className="font-medium text-coral-700 underline underline-offset-2">Create a free account</Link></>
          : 'New here? Your agency sends you an invite by email.'}
      </p>
      <p className="mt-2 text-sm text-stone-500"><Link to="/pricing" className="underline underline-offset-2">See plans and pricing</Link></p>
    </AuthShell>
  );
}
