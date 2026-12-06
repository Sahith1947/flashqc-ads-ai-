import { useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { api } from '../api';
import { useAuth } from '../auth';
import { Button, Field, Loading, inputClass } from '../ui';

export default function AcceptInvite() {
  const [params] = useSearchParams();
  const token = params.get('token');
  const { me, loading, mode, refresh, signInWithPassword } = useAuth();
  const navigate = useNavigate();
  const [name, setName] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  if (!token) return <p className="p-8">This invite link is incomplete. Open the link from your email again.</p>;
  if (loading) return <div className="p-8"><Loading /></div>;
  const needsSignIn = mode === 'supabase' && !me;

  async function accept(e) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const body = { token };
      if (!me && mode !== 'supabase') Object.assign(body, { name, password });
      const res = await api('/fq/invites/accept', { method: 'POST', body });
      if (!me && mode !== 'supabase') await signInWithPassword(res.email, password);
      else await refresh();
      navigate(`/w/${res.workspace_id}`);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex min-h-screen items-start justify-center bg-stone-50 px-4 pt-16">
      <div className="w-full max-w-sm rounded-lg border border-stone-200 bg-white p-6">
        <h1 className="mb-2 text-xl font-semibold">Join your workspace</h1>
        {needsSignIn ? (
          <p className="text-sm text-stone-700">
            <Link className="text-coral-700 underline" to={`/login?next=${encodeURIComponent(`/accept-invite?token=${token}`)}`}>
              Sign in with your invited email
            </Link>{' '}
            to accept.
          </p>
        ) : (
          <form onSubmit={accept}>
            {me ? (
              <p className="mb-4 text-sm text-stone-700">You’re signed in as {me.user.email}.</p>
            ) : (
              <>
                <p className="mb-4 text-sm text-stone-600">Set up your account. You’ll sign in with the email address this invite was sent to.</p>
                <Field label="Your name" htmlFor="name">
                  <input id="name" className={inputClass} value={name} onChange={(e) => setName(e.target.value)} />
                </Field>
                <Field label="Password" htmlFor="pw" hint="At least 10 characters.">
                  <input id="pw" type="password" autoComplete="new-password" className={inputClass}
                         value={password} onChange={(e) => setPassword(e.target.value)} />
                </Field>
              </>
            )}
            {error && <p role="alert" className="mb-3 text-sm text-red-700">{error}</p>}
            <Button variant="primary" className="w-full" type="submit" disabled={busy || (!me && password.length < 10)}>
              {busy ? 'Joining…' : 'Accept invite'}
            </Button>
          </form>
        )}
      </div>
    </div>
  );
}
