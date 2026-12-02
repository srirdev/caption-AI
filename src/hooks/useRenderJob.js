import { useCallback, useEffect, useRef, useState } from 'react';
import { deleteRenderJob, getRenderJob, startRender } from '../services/renderApi';

const POLL_INTERVAL_MS = 700;

/** Export stages in order. `preparing` happens in the browser (measure + upload). */
export const RENDER_STAGES = [
  { id: 'preparing_project', label: 'Uploading' },
  { id: 'processing_captions', label: 'Preparing captions' },
  { id: 'rendering_overlays', label: 'Adding text' },
  { id: 'encoding_video', label: 'Creating video' },
  { id: 'finalizing', label: 'Finishing' },
];

const sleep = (ms, signal) =>
  new Promise((resolve, reject) => {
    const timer = setTimeout(resolve, ms);
    signal.addEventListener('abort', () => {
      clearTimeout(timer);
      reject(new DOMException('Cancelled', 'AbortError'));
    });
  });

const newRequestId = () =>
  (crypto.randomUUID?.() ?? `${Date.now()}-${Math.random().toString(36).slice(2)}`).replace(/[^A-Za-z0-9_-]/g, '');

/**
 * Runs an export: build the render spec → upload → poll until the server
 * confirms a verified MP4. Progress values come from the upload and from
 * FFmpeg's own progress output; nothing is simulated.
 *
 * status: 'idle' | 'running' | 'completed' | 'error'
 */
export function useRenderJob() {
  const [status, setStatus] = useState('idle');
  const [stage, setStage] = useState(null);
  const [detail, setDetail] = useState(null);
  const [progress, setProgress] = useState(null); // 0–1 when reliable, else null
  const [encodeStartedAt, setEncodeStartedAt] = useState(null);
  const [result, setResult] = useState(null);
  const [jobId, setJobId] = useState(null);
  const [error, setError] = useState(null);

  const controllerRef = useRef(null);
  const jobIdRef = useRef(null);
  const runningRef = useRef(false);

  const stopActive = useCallback(() => {
    controllerRef.current?.abort();
    controllerRef.current = null;
    if (runningRef.current && jobIdRef.current) deleteRenderJob(jobIdRef.current);
    runningRef.current = false;
  }, []);

  // Cancel a running export (and free its server files) if the user leaves.
  useEffect(() => {
    window.addEventListener('pagehide', stopActive);
    return () => {
      window.removeEventListener('pagehide', stopActive);
      stopActive();
    };
  }, [stopActive]);

  const start = useCallback(
    async ({ file, buildSpec, settings }) => {
      if (runningRef.current) return; // one export at a time
      runningRef.current = true;
      const controller = new AbortController();
      controllerRef.current = controller;
      const { signal } = controller;
      const requestId = newRequestId();

      setStatus('running');
      setStage('preparing_project');
      setDetail('Measuring captions and overlays');
      setProgress(null);
      setEncodeStartedAt(null);
      setResult(null);
      setError(null);
      jobIdRef.current = null;
      setJobId(null);

      try {
        const spec = await buildSpec();
        if (signal.aborted) throw new DOMException('Cancelled', 'AbortError');

        setDetail('Uploading video to the renderer');
        let job = await startRender(file, {
          spec,
          settings,
          requestId,
          signal,
          onUploadProgress: (ratio) => setProgress(ratio),
        });
        jobIdRef.current = job.job_id;
        setJobId(job.job_id);

        while (!['completed', 'failed', 'cancelled'].includes(job.status)) {
          if (job.status === 'queued') {
            setStage('preparing_project');
            setDetail(job.detail ?? 'Starting the renderer');
            setProgress(null);
          } else {
            setStage(job.status);
            setDetail(job.detail ?? null);
            // Only encoding has a reliable percentage (from FFmpeg's -progress output).
            setProgress(job.status === 'encoding_video' ? job.progress : null);
            if (job.status === 'encoding_video') setEncodeStartedAt((t) => t ?? Date.now());
          }
          await sleep(POLL_INTERVAL_MS, signal);
          job = await getRenderJob(job.job_id, signal);
        }

        if (job.status === 'failed') throw new Error(job.error?.message ?? 'The export failed.');
        if (job.status === 'cancelled') throw new Error('The export was cancelled.');
        if (!job.download_available) throw new Error('The exported file is no longer available. Please export again.');

        runningRef.current = false;
        controllerRef.current = null;
        setResult(job.result);
        setStage('completed');
        setProgress(1);
        setStatus('completed');
      } catch (err) {
        const wasCancelled = err.name === 'AbortError';
        if (jobIdRef.current && runningRef.current) deleteRenderJob(jobIdRef.current);
        runningRef.current = false;
        controllerRef.current = null;
        if (wasCancelled) return;
        setError(err.message || 'The export failed.');
        setStatus('error');
      }
    },
    [],
  );

  /** Cancels a running export; the server stops FFmpeg and deletes temporary files. */
  const cancel = useCallback(() => {
    stopActive();
    setStatus('idle');
    setStage(null);
    setProgress(null);
  }, [stopActive]);

  /** Forgets a finished export and deletes its file from the server. */
  const discard = useCallback(() => {
    if (jobIdRef.current) deleteRenderJob(jobIdRef.current);
    jobIdRef.current = null;
    setJobId(null);
    setResult(null);
    setStatus('idle');
    setStage(null);
    setError(null);
  }, []);

  return { status, stage, detail, progress, encodeStartedAt, result, jobId, error, start, cancel, discard };
}
