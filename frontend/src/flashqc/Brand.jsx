import { Link } from 'react-router-dom';

export const BRAND = 'FlashQC Digi AI Ads';

// Logo mark: a bolt in a rounded square, drawn inline so it needs no asset.
export function Mark({ className = 'h-7 w-7' }) {
  return (
    <svg viewBox="0 0 32 32" className={className} aria-hidden="true">
      <rect width="32" height="32" rx="8" fill="#c4452d" />
      <path d="M18.5 5 9 18h6l-1.5 9L23 14h-6l1.5-9Z" fill="#fff" />
    </svg>
  );
}

export function Logo({ to = '/', className = '' }) {
  return (
    <Link to={to} className={`inline-flex items-center gap-2 font-semibold tracking-tight text-stone-900 ${className}`}>
      <Mark />
      <span>FlashQC Digi <span className="text-coral-700">AI Ads</span></span>
    </Link>
  );
}
