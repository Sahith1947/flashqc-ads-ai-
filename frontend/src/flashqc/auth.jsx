import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import { api, configureApi } from './api';

// VITE_AUTH_PROVIDER=supabase: Google or an emailed link (Supabase Auth).
// Otherwise: email + password against the FastAPI backend (dev and demo).
const MODE = import.meta.env.VITE_AUTH_PROVIDER === 'supabase' ? 'supabase' : 'local';
let supabase = null;
async function sb() {
  if (!supabase) {
    const { createClient } = await import('@supabase/supabase-js');
    // The anon/publishable key is designed to be public; no secrets here.
    supabase = createClient(import.meta.env.VITE_SUPABASE_URL, import.meta.env.VITE_SUPABASE_ANON_KEY);
  }
  return supabase;
}

const AuthCtx = createContext(null);
// eslint-disable-next-line react-refresh/only-export-components
export const useAuth = () => useContext(AuthCtx);

export function AuthProvider({ children }) {
  const [me, setMe] = useState(null);
  const [loading, setLoading] = useState(true);

  const signOutLocal = useCallback(() => {
    localStorage.removeItem('fq_token');
    setMe(null);
  }, []);

  useEffect(() => {
    configureApi({
      getToken: async () => {
        if (MODE === 'supabase') {
          const { data } = await (await sb()).auth.getSession();
          return data.session?.access_token || null;
        }
        return localStorage.getItem('fq_token');
      },
      unauthorized: () => setMe(null),
    });
  }, []);

  const refresh = useCallback(async () => {
    try {
      setMe(await api('/fq/me'));
    } catch {
      setMe(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    refresh();
    if (MODE === 'supabase') {
      let sub;
      sb().then((c) => {
        sub = c.auth.onAuthStateChange(() => refresh()).data.subscription;
      });
      return () => sub?.unsubscribe();
    }
  }, [refresh]);

  const value = useMemo(
    () => ({
      me,
      loading,
      mode: MODE,
      refresh,
      async signInWithPassword(email, password) {
        const data = await api('/auth/login/json', { method: 'POST', body: { email, password } });
        localStorage.setItem('fq_token', data.access_token);
        await refresh();
      },
      // create: true is sign-up (the API only lets the account in when
      // self sign-up is on, or the email has an invite).
      async sendLink(email, next = '/', create = false) {
        const { error } = await (await sb()).auth.signInWithOtp({
          email,
          options: { shouldCreateUser: create, emailRedirectTo: `${window.location.origin}${next}` },
        });
        if (error) throw error;
      },
      async signInWithGoogle(next = '/') {
        const { error } = await (await sb()).auth.signInWithOAuth({
          provider: 'google',
          options: { redirectTo: `${window.location.origin}${next}` },
        });
        if (error) throw error;
      },
      async signUpWithPassword(email, password, name) {
        const data = await api('/fq/signup', { method: 'POST', body: { email, password, name } });
        localStorage.setItem('fq_token', data.access_token);
        await refresh();
      },
      async signOut() {
        if (MODE === 'supabase') await (await sb()).auth.signOut();
        signOutLocal();
      },
    }),
    [me, loading, refresh, signOutLocal],
  );
  return <AuthCtx.Provider value={value}>{children}</AuthCtx.Provider>;
}
