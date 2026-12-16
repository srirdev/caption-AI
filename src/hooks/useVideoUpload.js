import { useCallback, useEffect, useRef, useState } from 'react';
import { useVideo } from '../context/VideoContext';
import {
  getFormatLabel,
  readFileLocally,
  readVideoMetadata,
  validateVideoFile,
} from '../utils/videoUtils';

// Reading the file accounts for most of the bar; metadata detection finishes it.
const READ_WEIGHT = 0.9;

const IDLE_PROGRESS = { percent: 0, stage: null, file: null, previewUrl: null };

/**
 * Handles choosing, validating and locally preparing a video file.
 *
 * status: 'idle' | 'processing' | 'error'
 * Once a file is ready it is stored in VideoContext and status returns to 'idle'.
 */
export function useVideoUpload() {
  const { setVideo } = useVideo();
  const [status, setStatus] = useState('idle');
  const [error, setError] = useState(null);
  const [progress, setProgress] = useState(IDLE_PROGRESS);
  const [isDragging, setIsDragging] = useState(false);

  const inputRef = useRef(null);
  const abortRef = useRef(null);
  const pendingUrlRef = useRef(null);
  const dragDepthRef = useRef(0);

  const releasePending = useCallback(() => {
    abortRef.current?.abort();
    abortRef.current = null;
    if (pendingUrlRef.current) {
      URL.revokeObjectURL(pendingUrlRef.current);
      pendingUrlRef.current = null;
    }
  }, []);

  useEffect(() => releasePending, [releasePending]);

  const processFile = useCallback(
    async (file) => {
      releasePending();

      const validation = validateVideoFile(file);
      if (!validation.valid) {
        setError(validation.error);
        setStatus('error');
        setProgress(IDLE_PROGRESS);
        return;
      }

      const controller = new AbortController();
      abortRef.current = controller;
      const url = URL.createObjectURL(file);
      pendingUrlRef.current = url;

      setError(null);
      setStatus('processing');
      setProgress({ percent: 0, stage: 'Opening video', file, previewUrl: url });

      try {
        await readFileLocally(file, {
          signal: controller.signal,
          onProgress: (ratio) =>
            setProgress((p) => ({ ...p, percent: Math.round(ratio * READ_WEIGHT * 100) })),
        });

        setProgress((p) => ({ ...p, stage: 'Almost ready' }));
        const audioOnly = ['MP3', 'WAV', 'M4A', 'FLAC'].includes(getFormatLabel(file));
        const metadata = await readVideoMetadata(url, { signal: controller.signal, audioOnly });

        // Hand ownership of the URL to the context.
        pendingUrlRef.current = null;
        abortRef.current = null;
        setVideo({
          file,
          url,
          name: file.name,
          size: file.size,
          type: file.type,
          format: getFormatLabel(file),
          ...metadata,
          addedAt: Date.now(),
        });
        setProgress(IDLE_PROGRESS);
        setStatus('idle');
      } catch (err) {
        if (err.name === 'AbortError') return;
        releasePending();
        setError(err.message || 'Something went wrong while reading this video.');
        setStatus('error');
        setProgress(IDLE_PROGRESS);
      }
    },
    [releasePending, setVideo],
  );

  const cancel = useCallback(() => {
    releasePending();
    setProgress(IDLE_PROGRESS);
    setStatus('idle');
  }, [releasePending]);

  const dismissError = useCallback(() => {
    setError(null);
    setStatus('idle');
  }, []);

  const openFilePicker = useCallback(() => inputRef.current?.click(), []);

  const handleInputChange = useCallback(
    (event) => {
      const file = event.target.files?.[0];
      // Reset so selecting the same file again still triggers onChange.
      event.target.value = '';
      if (file) processFile(file);
    },
    [processFile],
  );

  const hasFiles = (event) => Array.from(event.dataTransfer?.types ?? []).includes('Files');

  const dragHandlers = {
    onDragEnter: (event) => {
      if (!hasFiles(event)) return;
      event.preventDefault();
      dragDepthRef.current += 1;
      setIsDragging(true);
    },
    onDragOver: (event) => {
      if (!hasFiles(event)) return;
      event.preventDefault();
      event.dataTransfer.dropEffect = 'copy';
    },
    onDragLeave: (event) => {
      if (!hasFiles(event)) return;
      dragDepthRef.current = Math.max(0, dragDepthRef.current - 1);
      if (dragDepthRef.current === 0) setIsDragging(false);
    },
    onDrop: (event) => {
      event.preventDefault();
      dragDepthRef.current = 0;
      setIsDragging(false);
      const files = event.dataTransfer?.files;
      if (!files?.length) return;
      if (files.length > 1) {
        setError('Please drop one video at a time.');
        setStatus('error');
        return;
      }
      processFile(files[0]);
    },
  };

  return {
    status,
    error,
    progress,
    isDragging,
    isProcessing: status === 'processing',
    inputRef,
    processFile,
    openFilePicker,
    handleInputChange,
    dragHandlers,
    cancel,
    dismissError,
  };
}
