import { createContext, useCallback, useContext, useEffect, useMemo, useReducer, useRef, useState } from 'react';
import { useVideo } from './VideoContext';
import { DEFAULT_GENERATION_SETTINGS } from '../data/creativeOptions';
import {
  cancelAnalysisJob,
  generateText,
  getAiStatus,
  getAnalysisJob,
  startAnalysis,
} from '../services/creativeApi';

const CreativeContext = createContext(null);
const POLL_INTERVAL_MS = 700;

const initialState = {
  videoUrl: null,
  analysis: null, // server analysis result; reused for the whole editing session
  analysisTranscriptCount: 0, // transcript lines the analysis was based on
  suggestions: [], // server suggestions + { addedOverlayId }
  selectedIds: [],
  settings: DEFAULT_GENERATION_SETTINGS,
};

function reducer(state, action) {
  switch (action.type) {
    case 'reset_for_video':
      return { ...initialState, settings: state.settings, videoUrl: action.videoUrl };
    case 'set_analysis':
      return { ...state, analysis: action.analysis, analysisTranscriptCount: action.transcriptCount };
    case 'settings':
      return { ...state, settings: { ...state.settings, ...action.patch } };
    case 'add_suggestions':
      return { ...state, suggestions: [...action.suggestions, ...state.suggestions] };
    case 'replace_suggestion':
      return {
        ...state,
        suggestions: state.suggestions.map((s) => (s.id === action.id ? action.suggestion : s)),
        selectedIds: state.selectedIds.filter((id) => id !== action.id),
      };
    case 'update_suggestion':
      return { ...state, suggestions: state.suggestions.map((s) => (s.id === action.id ? { ...s, ...action.patch } : s)) };
    case 'remove_suggestion':
      return {
        ...state,
        suggestions: state.suggestions.filter((s) => s.id !== action.id),
        selectedIds: state.selectedIds.filter((id) => id !== action.id),
      };
    case 'toggle_selected':
      return {
        ...state,
        selectedIds: state.selectedIds.includes(action.id)
          ? state.selectedIds.filter((id) => id !== action.id)
          : [...state.selectedIds, action.id],
      };
    case 'clear_selection':
      return { ...state, selectedIds: [] };
    default:
      return state;
  }
}

const sleep = (ms, signal) =>
  new Promise((resolve, reject) => {
    const timer = setTimeout(resolve, ms);
    signal.addEventListener('abort', () => {
      clearTimeout(timer);
      reject(new DOMException('Cancelled', 'AbortError'));
    });
  });

/**
 * AI creative-text session state (Phase 4). Lives above the router so a
 * running analysis, its result and the suggestions survive tab switches and
 * navigation; everything resets when the video changes.
 */
export function CreativeProvider({ children }) {
  const { video } = useVideo();
  const [state, dispatch] = useReducer(reducer, initialState);
  const stateRef = useRef(state);
  stateRef.current = state;

  const [aiStatus, setAiStatus] = useState({ loading: true });
  const [analysisJob, setAnalysisJob] = useState({ status: 'idle' }); // { status, stage, detail, progress, error }
  const [generation, setGeneration] = useState({ status: 'idle' }); // { status, mode, targetId, error }
  const analysisRef = useRef({ controller: null, jobId: null });
  const generationRef = useRef(null);

  const videoUrl = video?.url ?? null;

  const stopAnalysis = useCallback(() => {
    analysisRef.current.controller?.abort();
    if (analysisRef.current.jobId) cancelAnalysisJob(analysisRef.current.jobId);
    analysisRef.current = { controller: null, jobId: null };
  }, []);

  useEffect(() => {
    if (stateRef.current.videoUrl === videoUrl) return;
    stopAnalysis();
    generationRef.current?.abort();
    dispatch({ type: 'reset_for_video', videoUrl });
    setAnalysisJob({ status: 'idle' });
    setGeneration({ status: 'idle' });
  }, [videoUrl, stopAnalysis]);

  useEffect(() => {
    window.addEventListener('pagehide', stopAnalysis);
    return () => window.removeEventListener('pagehide', stopAnalysis);
  }, [stopAnalysis]);

  const refreshAiStatus = useCallback(async () => {
    setAiStatus((s) => ({ ...s, loading: true }));
    try {
      setAiStatus({ loading: false, ...(await getAiStatus()) });
    } catch (error) {
      setAiStatus({ loading: false, configured: false, reachable: false, offline: true, message: error.message });
    }
  }, []);

  useEffect(() => {
    refreshAiStatus();
  }, [refreshAiStatus]);

  const analyze = useCallback(
    async ({ transcript }) => {
      if (!video) return;
      stopAnalysis();
      const controller = new AbortController();
      analysisRef.current = { controller, jobId: null };
      const { signal } = controller;
      setAnalysisJob({ status: 'running', stage: 'uploading', detail: 'Sending video for analysis', progress: 0 });

      try {
        let job = await startAnalysis(video.file, {
          duration: video.duration,
          transcript,
          signal,
          onUploadProgress: (ratio) => setAnalysisJob((j) => ({ ...j, progress: ratio })),
        });
        analysisRef.current.jobId = job.job_id;
        while (!['completed', 'failed', 'cancelled'].includes(job.status)) {
          setAnalysisJob({
            status: 'running',
            stage: job.status,
            detail: job.status === 'queued' ? 'Waiting for another task to finish' : job.detail,
            progress: job.progress ?? 0,
          });
          await sleep(POLL_INTERVAL_MS, signal);
          job = await getAnalysisJob(job.job_id, signal);
        }
        if (job.status !== 'completed') throw new Error(job.error?.message ?? 'Video analysis was cancelled.');

        dispatch({ type: 'set_analysis', analysis: job.result, transcriptCount: transcript.length });
        cancelAnalysisJob(job.job_id); // Result is in the browser; free it on the server.
        analysisRef.current = { controller: null, jobId: null };
        setAnalysisJob({ status: 'completed' });
      } catch (error) {
        if (error.name === 'AbortError') return;
        stopAnalysis();
        setAnalysisJob({ status: 'error', error: error.message || 'Video analysis failed.' });
      }
    },
    [video, stopAnalysis],
  );

  const cancelAnalysis = useCallback(() => {
    stopAnalysis();
    setAnalysisJob({ status: 'idle' });
  }, [stopAnalysis]);

  /**
   * mode: 'replace' (new batch on top), 'more' (same settings, avoid repeats),
   * or 'regenerate' (replace one suggestion, same category and anchor).
   */
  const generate = useCallback(async ({ transcript, existingTexts = [], mode = 'replace', target = null }) => {
    const { analysis, settings, suggestions } = stateRef.current;
    if (!analysis?.ai_used) return;
    generationRef.current?.abort();
    const controller = new AbortController();
    generationRef.current = controller;
    setGeneration({ status: 'running', mode, targetId: target?.id ?? null });

    const body = {
      analysis,
      transcript,
      text_type: target?.category ?? settings.textType,
      style: target?.style ?? settings.style,
      tone: settings.tone,
      language: target?.language ?? settings.language,
      count: target ? 1 : settings.count,
      instructions: settings.instructions,
      anchor: target?.anchor ?? null,
      avoid: [...new Set([...suggestions.map((s) => s.text), ...existingTexts])].slice(0, 40),
    };

    try {
      const result = await generateText(body, controller.signal);
      if (target) {
        dispatch({ type: 'replace_suggestion', id: target.id, suggestion: result.suggestions[0] });
      } else {
        dispatch({ type: 'add_suggestions', suggestions: result.suggestions });
      }
      setGeneration({ status: 'idle' });
    } catch (error) {
      if (error.name === 'AbortError') return;
      setGeneration({ status: 'error', mode, targetId: target?.id ?? null, error: error.message, code: error.code });
    } finally {
      if (generationRef.current === controller) generationRef.current = null;
    }
  }, []);

  const cancelGeneration = useCallback(() => {
    generationRef.current?.abort();
    setGeneration({ status: 'idle' });
  }, []);

  const actions = useMemo(
    () => ({
      setSettings: (patch) => dispatch({ type: 'settings', patch }),
      updateSuggestion: (id, patch) => dispatch({ type: 'update_suggestion', id, patch }),
      removeSuggestion: (id) => dispatch({ type: 'remove_suggestion', id }),
      toggleSelected: (id) => dispatch({ type: 'toggle_selected', id }),
      clearSelection: () => dispatch({ type: 'clear_selection' }),
    }),
    [],
  );

  const current = state.videoUrl === videoUrl ? state : { ...initialState, settings: state.settings, videoUrl };
  const value = useMemo(
    () => ({
      ...current,
      ...actions,
      aiStatus,
      refreshAiStatus,
      analysisJob,
      analyze,
      cancelAnalysis,
      generation,
      generate,
      cancelGeneration,
    }),
    [current, actions, aiStatus, refreshAiStatus, analysisJob, analyze, cancelAnalysis, generation, generate, cancelGeneration],
  );

  return <CreativeContext.Provider value={value}>{children}</CreativeContext.Provider>;
}

export function useCreative() {
  const context = useContext(CreativeContext);
  if (!context) throw new Error('useCreative must be used inside <CreativeProvider>.');
  return context;
}
