/**
 * Client for the video export endpoints (see backend/app/main.py).
 */
import { request, uploadForm } from './transcriptionApi';

const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/$/, '');

/**
 * Uploads the original video plus the render spec and settings.
 * `requestId` makes the call idempotent: a repeated submit returns the same job.
 */
export function startRender(file, { spec, settings, requestId, signal, onUploadProgress }) {
  const form = new FormData();
  form.append('file', file, file.name);
  form.append('spec', new Blob([JSON.stringify(spec)], { type: 'application/json' }), 'spec.json');
  form.append('settings', JSON.stringify(settings));
  form.append('request_id', requestId);
  return uploadForm('/api/render', form, { signal, onUploadProgress });
}

export function getRenderJob(jobId, signal) {
  return request(`/api/render/${encodeURIComponent(jobId)}`, { signal });
}

/** Cancels a running export or deletes a finished one's file on the server. */
export function deleteRenderJob(jobId) {
  return request(`/api/render/${encodeURIComponent(jobId)}`, { method: 'DELETE', keepalive: true }).catch(() => {});
}

export function renderDownloadUrl(jobId, { inline = false } = {}) {
  return `${API_BASE}/api/render/${encodeURIComponent(jobId)}/download${inline ? '?inline=1' : ''}`;
}
