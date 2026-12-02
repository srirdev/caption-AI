import { useCallback, useEffect, useState } from 'react';
import { getHealth } from '../services/transcriptionApi';

const RECHECK_MS = 3000;

/**
 * Checks that the caption backend is reachable and its model is loaded.
 * status: 'checking' | 'ready' | 'loading' | 'offline'
 */
export function useServiceStatus() {
  const [state, setState] = useState({ status: 'checking', message: null });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    let timer = null;

    const check = async () => {
      try {
        const health = await getHealth(controller.signal);
        const model = health.model?.status;
        if (model === 'error') {
          setState({ status: 'offline', message: 'The speech model failed to load. Check the backend logs.' });
        } else if (!health.ffmpeg) {
          setState({ status: 'offline', message: 'FFmpeg is not available on the caption service.' });
        } else if (model === 'ready' || model === 'not_loaded') {
          // "not_loaded" means the model loads on the first request.
          setState({ status: 'ready', message: null });
          return;
        } else {
          setState({ status: 'loading', message: null });
        }
      } catch (error) {
        if (error.name === 'AbortError') return;
        setState({ status: 'offline', message: error.message });
      }
      timer = setTimeout(check, RECHECK_MS);
    };

    check();
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [attempt]);

  const retry = useCallback(() => {
    setState({ status: 'checking', message: null });
    setAttempt((n) => n + 1);
  }, []);

  return { ...state, retry };
}
