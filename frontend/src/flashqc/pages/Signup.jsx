import { useState } from 'react';
import { Link, Navigate } from 'react-router-dom';
import { useAuth } from '../auth';
import { useLoad } from '../useLoad';
import { Button, Field, Loading, inputClass } from '../ui';
import AuthShell, { Divider, GoogleButton } from './AuthShell';
import { useGoogle } from '../useGoogle';

export default function Signup() {
  const { me, mode, sendLink, signUpWithPassword } = useAuth();
  const { data: cfg, loading } = useLoad('/fq/auth-config');
  const [google, googleBusy] = useGoogle('/welcome');
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [sent, setSent] = useState(false);
  if (me) return <Navigate to="/" replace />;
  if (loading) return <AuthShell><Loading /></AuthShell>;
  if (cfg && !cfg.self_signup) {
    return (
      <AuthShell>
        <h1 className="text-2xl font-semibold tracking-tight text-stone-900">Accounts are by invitation</h1>
        <p className="mt-2 text-[15px] text-stone-600">Ask your agency to invite you. The link in their email creates your account.</p>
        <p className="mt-6 text-sm"><Link to="/login" className="font-medium text-coral-700 underline underline-offset-2">Back to sign in</Link></p>
      </AuthShell>
    );
  }

  async function submit(e) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      if (mode === 'supabase') {
        await sendLink(email.trim(), '/welcome', true);
        setSent(true);
      } else {
        await signUpWithPassword(email.trim(), password, name.trim());
      }
    } catch (err) {
      setError(mode === 'supabase' ? 'We couldn’t send a link to that email. Check it and try again.' : err.message);
    } finally {
      setBusy(false);
    }
  }

  const short = mode !== 'supabase' && password.length > 0 && password.length < 10;
  return (
    <AuthShell>
      <h1 className="text-2xl font-semibold tracking-tight text-stone-900">Create your free account</h1>
      <p className="mt-1 text-[15px] text-stone-600">Free plan, no card. Upgrade only if you need more.</p>
      {sent ? (
        <div className="mt-6 rounded-xl border border-stone-200 bg-white p-5 text-[15px] text-stone-700 shadow-card">
          Check your inbox. We sent a link to <strong>{email}</strong>. Open it to finish creating your account.
        </div>
      ) : (
        <>
          <div className="mt-6"><GoogleButton onClick={google} busy={googleBusy}>Sign up with Google</GoogleButton></div>
          <Divider />
          <form onSubmit={submit} noValidate>
            {mode !== 'supabase' && (
              <Field label="Your name" htmlFor="name">
                <input id="name" autoComplete="name" className={inputClass} value={name} onChange={(e) => setName(e.target.value)} />
              </Field>
            )}
            <Field label="Work email" htmlFor="email">
              <input id="email" type="email" autoComplete="email" required className={inputClass}
                     value={email} onChange={(e) => setEmail(e.target.value)} />
            </Field>
            {mode !== 'supabase' && (
              <Field label="Password" htmlFor="password" hint="At least 10 characters.">
                <input id="password" type="password" autoComplete="new-password" required minLength={10} className={inputClass}
                       aria-invalid={short} value={password} onChange={(e) => setPassword(e.target.value)} />
              </Field>
            )}
            {error && <p role="alert" className="mb-3 text-sm text-red-700">{error}</p>}
            <Button variant="primary" size="lg" type="submit" className="w-full"
                    disabled={busy || !email || (mode !== 'supabase' && password.length < 10)}>
              {busy ? 'Creating…' : mode === 'supabase' ? 'Email me a link' : 'Create account'}
            </Button>
          </form>
        </>
      )}
      <p className="mt-6 text-sm text-stone-600">
        Already have an account? <Link to="/login" className="font-medium text-coral-700 underline underline-offset-2">Sign in</Link>
      </p>
    </AuthShell>
  );
}
