import { CheckCircle2 } from 'lucide-react';
import { Logo } from '../Brand';

const POINTS = [
  'Paste your website. We read it and draft your first ad.',
  'Run Facebook and Instagram ads without the jargon.',
  'See what each lead costs, compared with similar businesses.',
];

// Shared frame for sign-in and sign-up: a short promise on the left, the
// form on the right. On phones the promise drops below the form.
export default function AuthShell({ children }) {
  return (
    <div className="min-h-screen bg-canvas">
      <div className="mx-auto grid min-h-screen max-w-6xl lg:grid-cols-2">
        <div className="flex flex-col px-5 pb-10 pt-8 sm:px-10 lg:justify-center lg:py-16">
          <Logo className="mb-10 text-lg lg:mb-14" />
          <div className="w-full max-w-sm">{children}</div>
        </div>
        <div className="hidden flex-col justify-center border-l border-stone-200 bg-white px-12 lg:flex">
          <p className="text-sm font-medium text-coral-700">Ads for small businesses</p>
          <h2 className="mt-2 max-w-md text-3xl font-semibold tracking-tight text-stone-900">
            Your first Meta ad in about 10 minutes.
          </h2>
          <ul className="mt-8 space-y-4">
            {POINTS.map((p) => (
              <li key={p} className="flex gap-3 text-[15px] text-stone-700">
                <CheckCircle2 className="mt-0.5 h-5 w-5 flex-none text-coral-600" aria-hidden="true" />{p}
              </li>
            ))}
          </ul>
          <p className="mt-10 text-sm text-stone-500">Free to start. No card needed. New ads are always created paused.</p>
        </div>
      </div>
    </div>
  );
}

export function GoogleButton({ onClick, busy, children = 'Continue with Google' }) {
  return (
    <button type="button" onClick={onClick} disabled={busy}
            className="flex min-h-[44px] w-full items-center justify-center gap-3 rounded-lg border border-stone-300 bg-white px-4 py-2.5 text-[15px] font-medium text-stone-900 shadow-sm hover:bg-stone-50 disabled:opacity-60">
      <svg viewBox="0 0 48 48" className="h-5 w-5" aria-hidden="true">
        <path fill="#FFC107" d="M43.6 20.5H42V20H24v8h11.3C33.7 32.7 29.2 36 24 36c-6.6 0-12-5.4-12-12s5.4-12 12-12c3.1 0 5.8 1.2 7.9 3l5.7-5.7C34 6.1 29.3 4 24 4 12.9 4 4 12.9 4 24s8.9 20 20 20 20-8.9 20-20c0-1.3-.1-2.4-.4-3.5z" />
        <path fill="#FF3D00" d="m6.3 14.7 6.6 4.8C14.7 15.1 19 12 24 12c3.1 0 5.8 1.2 7.9 3l5.7-5.7C34 6.1 29.3 4 24 4 16.3 4 9.7 8.3 6.3 14.7z" />
        <path fill="#4CAF50" d="M24 44c5.2 0 9.9-2 13.4-5.2l-6.2-5.2C29.2 35.1 26.7 36 24 36c-5.2 0-9.6-3.3-11.3-8l-6.5 5C9.5 39.6 16.2 44 24 44z" />
        <path fill="#1976D2" d="M43.6 20.5H42V20H24v8h11.3c-.8 2.2-2.2 4.2-4.1 5.6l6.2 5.2C37 39.2 44 34 44 24c0-1.3-.1-2.4-.4-3.5z" />
      </svg>
      {children}
    </button>
  );
}

export function Divider() {
  return (
    <div className="my-5 flex items-center gap-3 text-xs text-stone-500">
      <span className="h-px flex-1 bg-stone-200" />or<span className="h-px flex-1 bg-stone-200" />
    </div>
  );
}
