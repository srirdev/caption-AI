/**
 * Client for the AI creative-text endpoints (see backend/app/main.py).
 */
import { request, uploadForm } from './transcriptionApi';

export function getAiStatus(signal) {
  return request('/api/ai/status', { signal });
}

/**
 * Uploads the video for scene/frame analysis. `transcript` (caption lines)
 * gives the AI speech context. The server deletes the video once frames
 * are extracted, and the frames once they have been analysed.
 */
export function startAnalysis(file, { duration, transcript, signal, onUploadProgress }) {
  const form = new FormData();
  form.append('file', file, file.name);
  if (Number.isFinite(duration)) form.append('duration', String(duration));
  if (transcript?.length) form.append('transcript', JSON.stringify(transcript));
  return uploadForm('/api/video/analyze', form, { signal, onUploadProgress });
}

export function getAnalysisJob(jobId, signal) {
  return request(`/api/video/analyze/${encodeURIComponent(jobId)}`, { signal });
}

export function cancelAnalysisJob(jobId) {
  return request(`/api/video/analyze/${encodeURIComponent(jobId)}`, { method: 'DELETE', keepalive: true }).catch(
    () => {},
  );
}

/** Returns { suggestions: [...] }. Throws ApiError (e.g. code 'ai_not_configured'). */
export function generateText(body, signal) {
  return request('/api/video/generate-text', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
    signal,
  });
}
