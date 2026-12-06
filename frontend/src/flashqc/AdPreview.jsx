import { useState } from 'react';
import { ImageOff } from 'lucide-react';

// How the ad will roughly look in a feed. Generic styling: the real layout
// varies by app and placement.
export default function AdPreview({ pageName, text, image, headline, description, cta = 'Sign up' }) {
  const [more, setMore] = useState(false);
  const [broken, setBroken] = useState(null);
  const long = (text || '').length > 125;
  const shown = long && !more ? `${text.slice(0, 125).trimEnd()}… ` : text;
  return (
    <div className="mx-auto w-full max-w-[360px] overflow-hidden rounded-2xl border border-stone-200 bg-white shadow-lift">
      <div className="flex items-center gap-2.5 px-3 pt-3">
        <span className="flex h-9 w-9 items-center justify-center rounded-full bg-stone-800 text-sm font-semibold text-white" aria-hidden="true">
          {(pageName || '?').trim().charAt(0).toUpperCase()}
        </span>
        <div className="leading-tight">
          <p className="text-sm font-semibold text-stone-900">{pageName || 'Your Page'}</p>
          <p className="text-xs text-stone-500">Sponsored</p>
        </div>
      </div>
      <p className="whitespace-pre-line break-words px-3 py-2.5 text-sm text-stone-900">
        {shown || <span className="text-stone-400">Your main text appears here.</span>}
        {long && <button type="button" className="font-medium text-stone-500" onClick={() => setMore((m) => !m)}>{more ? ' See less' : 'See more'}</button>}
      </p>
      <div className="aspect-[1.91/1] w-full bg-stone-100">
        {image && broken !== image ? (
          <img src={image} alt="" className="h-full w-full object-cover" onError={() => setBroken(image)} />
        ) : (
          <div className="flex h-full flex-col items-center justify-center gap-1 text-xs text-stone-500">
            <ImageOff className="h-5 w-5" aria-hidden="true" />
            {image ? 'Image preview not available here' : 'Choose an image'}
          </div>
        )}
      </div>
      <div className="flex items-center gap-3 bg-stone-50 px-3 py-2.5">
        <div className="min-w-0 flex-1">
          <p className="truncate text-sm font-semibold text-stone-900">{headline || 'Your headline'}</p>
          <p className="truncate text-xs text-stone-500">{description || 'Short description'}</p>
        </div>
        <span className="flex-none rounded-md bg-stone-200 px-3 py-1.5 text-sm font-medium text-stone-900">{cta}</span>
      </div>
    </div>
  );
}
