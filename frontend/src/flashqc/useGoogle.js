import { useState } from 'react';
import { useAuth } from './auth';
import { useToast } from '../context/ToastContext';

export function useGoogle(next) {
  const { mode, signInWithGoogle } = useAuth();
  const { showError, showInfo } = useToast();
  const [busy, setBusy] = useState(false);
  async function go() {
    if (mode !== 'supabase') {
      showInfo('Google sign-in turns on when the app is connected to Supabase. Use email for now.');
      return;
    }
    setBusy(true);
    try {
      await signInWithGoogle(next); // leaves the page on success
    } catch {
      showError('Google sign-in didn’t start. Try again, or use your email.');
      setBusy(false);
    }
  }
  return [go, busy];
}
