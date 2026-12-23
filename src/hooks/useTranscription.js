import { useCallback, useEffect, useRef, useState } from 'react';
import {
  cancelTranscriptionJob,
  getTranscriptionJob,
  startTranscription,
} from '../services/transcriptionApi';

const POLL_INTERVAL_MS = 700;

/** Ordered processing stages shown to the user. */
export const STAGES = [
  { id: 'preparing', label: 'Preparing video' },
  { id: 'extracting_audio', label: 'Extracting audio' },
  { id: 'transcribing', label: 'Transcribing speech' },
  { id: 'generating_captions', label: 'Generating captions' },
  { id: 'completed', label: 'Captions ready' },
];

// Backend job states that map onto the "Preparing video" stage.
const PREPARING_STATES = new Set(['uploading', 'queued']);

const sleep = (ms, signal) =>
  new Promise((resolve, reject) => {
    const timer = setTimeout(resolve, ms);
    signal.addEventListener('abort', () => {
      clearTimeout(timer);
      reject(new DOMException('Cancelled', 'AbortError'));
    });
  });

/**
 * Runs a captioning job: upload → poll → hand captions to `onComplete`.
 *
 * status: 'idle' | 'running' | 'completed' | 'error'
 * stage:  one of STAGES ids while running
 */
export function useTranscription({ onComplete }) {
  const [status, setStatus] = useState('idle');
  const [stage, setStage] = useState(null);
  const [detail, setDetail] = useState(null); // e.g. "Waiting for another video to finish"
  const [progress, setProgress] = useState(0);
  const [error, setError] = useState(null);

  const controllerRef = useRef(null);
  const jobIdRef = useRef(null);
  const onCompleteRef = useRef(onComplete);
  onCompleteRef.current = onComplete;

  const stopActiveJob = useCallback(() => {
    controllerRef.current?.abort();
    controllerRef.current = null;
    if (jobIdRef.current) {
      cancelTranscriptionJob(jobIdRef.current);
      jobIdRef.current = null;
    }
  }, []);

  // Cancel and clean up server-side files if the user leaves mid-job.
  useEffect(() => {
    window.addEventListener('pagehide', stopActiveJob);
    return () => {
      window.removeEventListener('pagehide', stopActiveJob);
      stopActiveJob();
    };
  }, [stopActiveJob]);

  const start = useCallback(
    async ({ file, language, duration, options }) => {
      stopActiveJob();
      const controller = new AbortController();
      controllerRef.current = controller;
      const { signal } = controller;

      setStatus('running');
      setStage('preparing');
      setDetail('Sending video to the caption service');
      setProgress(0);
      setError(null);

      try {
        let job = await startTranscription(file, {
          language,
          duration,
          options,
          signal,
          onUploadProgress: (ratio) => setProgress(ratio),
        });
        jobIdRef.current = job.job_id;

        while (!['completed', 'failed', 'cancelled'].includes(job.status)) {
          if (PREPARING_STATES.has(job.status)) {
            setStage('preparing');
            setDetail('Waiting for another video to finish');
            setProgress(1);
          } else {
            setStage(job.status);
            setDetail(job.detail ?? null);
            setProgress(job.progress ?? 0);
          }
          await sleep(POLL_INTERVAL_MS, signal);
          job = await getTranscriptionJob(job.job_id, signal);
        }

        if (job.status === 'failed') {
          throw new Error(job.error?.message ?? 'Caption generation failed.');
        }
        if (job.status === 'cancelled') {
          throw new Error('Caption generation was cancelled.');
        }

        const { result } = job;
        onCompleteRef.current(result.captions, {
          language: result.language,
          languageName: result.language_name,
          languageProbability: result.language_probability,
          languageSource: result.language_source,
          duration: result.duration,
          wordTimestamps: result.word_timestamps,
          model: result.model,
          decoding: result.decoding,
          device: result.device,
          options: result.options,
          processingSeconds: result.processing_seconds,
          audioQuality: result.audio_quality,
          warnings: result.warnings ?? [],
        });

        // The result is in the browser now; free it on the server.
        cancelTranscriptionJob(job.job_id);
        jobIdRef.current = null;
        controllerRef.current = null;
        setStage('completed');
        setStatus('completed');
      } catch (err) {
        if (err.name === 'AbortError') return;
        if (jobIdRef.current) {
          cancelTranscriptionJob(jobIdRef.current);
          jobIdRef.current = null;
        }
        controllerRef.current = null;
        setError(err.message || 'Caption generation failed.');
        setStatus('error');
      }
    },
    [stopActiveJob],
  );

  const cancel = useCallback(() => {
    stopActiveJob();
    setStatus('idle');
    setStage(null);
    setDetail(null);
    setProgress(0);
  }, [stopActiveJob]);

  const reset = useCallback(() => {
    setStatus('idle');
    setStage(null);
    setError(null);
  }, []);

  return { status, stage, detail, progress, error, start, cancel, reset };
}
