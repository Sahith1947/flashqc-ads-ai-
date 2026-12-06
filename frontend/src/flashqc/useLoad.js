import { useCallback, useEffect, useState } from 'react';
import { api } from './api';

// Fetch a path; returns {data, error, loading, reload}. While a new request
// is in flight the previous data stays on screen; stale responses are ignored.
export function useLoad(path) {
  const [n, setN] = useState(0);
  const key = path ? `${path}#${n}` : null;
  const [state, setState] = useState({ key: null, data: null, error: null });
  useEffect(() => {
    if (!key) return undefined;
    let live = true;
    api(path)
      .then((data) => live && setState({ key, data, error: null }))
      .catch((e) => live && setState((s) => ({ key, data: s.data, error: e.message })));
    return () => {
      live = false;
    };
  }, [key, path]);
  const reload = useCallback(() => setN((x) => x + 1), []);
  const loading = !!key && state.key !== key;
  return { data: state.data, error: loading ? null : state.error, loading, reload };
}
