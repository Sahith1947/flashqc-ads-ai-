// All calls go to the same origin (/api/v1). Locally Vite proxies it to
// FastAPI; on Vercel a rewrite does, so OAuth cookies stay first-party.
const BASE = import.meta.env.VITE_API_URL || '/api/v1';

let tokenGetter = () => null;
let onUnauthorized = () => {};
export function configureApi({ getToken, unauthorized }) {
  tokenGetter = getToken;
  onUnauthorized = unauthorized;
}

export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

function messageFrom(data, status) {
  const d = data && data.detail;
  if (typeof d === 'string') return d;
  if (Array.isArray(d)) {
    return d.map((e) => (e.msg || '').replace(/^Value error, /, '')).filter(Boolean).join(' ');
  }
  if (status >= 500) return 'Something went wrong on our side. Try again in a minute.';
  return `Request failed (${status}).`;
}

export async function api(path, { method = 'GET', body, raw = false } = {}) {
  const headers = {};
  const token = await tokenGetter();
  if (token) headers.Authorization = `Bearer ${token}`;
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  let res;
  try {
    res = await fetch(`${BASE}${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      credentials: 'same-origin',
    });
  } catch {
    throw new ApiError("Can't reach the server. Check your connection and try again.", 0);
  }
  if (res.status === 401) onUnauthorized();
  if (raw) {
    if (!res.ok) throw new ApiError(messageFrom(await res.json().catch(() => null), res.status), res.status);
    return res;
  }
  const data = await res.json().catch(() => null);
  if (!res.ok) throw new ApiError(messageFrom(data, res.status), res.status);
  return data;
}

export const ws = (id) => `/fq/workspaces/${id}`;
