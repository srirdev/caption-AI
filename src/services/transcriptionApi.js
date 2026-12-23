/**
 * Client for the CaptionCraft backend (see backend/app/main.py).
 * In development Vite proxies /api to the FastAPI server.
 */
const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/$/, '');

export class ApiError extends Error {
  constructor(message, { code = 'api_error', status = 0 } = {}) {
    super(message);
    this.name = 'ApiError';
    this.code = code;
    this.status = status;
  }
}

const OFFLINE_MESSAGE =
  'The caption service is not reachable. Make sure the backend is running (see README), then try again.';

async function parseError(response) {
  try {
    const body = await response.json();
    if (body?.error?.message) {
      return new ApiError(body.error.message, { code: body.error.code, status: response.status });
    }
  } catch {
    // Fall through to a generic error.
  }
  if (response.status >= 502 && response.status <= 504) {
    return new ApiError(OFFLINE_MESSAGE, { code: 'service_unavailable', status: response.status });
  }
  return new ApiError(`Request failed (${response.status}).`, { status: response.status });
}

export async function request(path, options) {
  let response;
  try {
    response = await fetch(`${API_BASE}${path}`, options);
  } catch (error) {
    if (error.name === 'AbortError') throw error;
    throw new ApiError(OFFLINE_MESSAGE, { code: 'service_unavailable' });
  }
  if (!response.ok) throw await parseError(response);
  return response.status === 204 ? null : response.json();
}

export function getHealth(signal) {
  return request('/api/health', { signal });
}

/** Uploads the video and starts a captioning job. */
/**
 * `options` (all optional): { model, vad, wordTimestamps, enhance, keywords }.
 * Omitted options keep the server defaults.
 */
export function startTranscription(file, { language, duration, options = {}, signal, onUploadProgress }) {
  const form = new FormData();
  form.append('file', file, file.name);
  form.append('language', language);
  if (Number.isFinite(duration)) form.append('duration', String(duration));
  const fields = {
    model: options.model,
    profile: options.profile,
    conversational: options.conversational,
    reviewed: options.reviewed,
    correction: options.correction,
    inspector: options.inspector,
    separate_music: options.separateMusic,
    spellings: options.spellings,
    vad: options.vad,
    word_timestamps: options.wordTimestamps,
    enhance: options.enhance,
    keywords: options.keywords,
  };
  for (const [key, value] of Object.entries(fields)) if (value !== undefined && value !== null) form.append(key, String(value));
  return uploadForm('/api/transcribe', form, { signal, onUploadProgress });
}

/**
 * POSTs multipart form data with upload progress. Uses XHR because fetch
 * cannot report upload progress. Shared by transcription and video analysis.
 */
export function uploadForm(path, form, { signal, onUploadProgress } = {}) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    const abort = () => xhr.abort();
    signal?.addEventListener('abort', abort);
    const done = () => signal?.removeEventListener('abort', abort);

    xhr.open('POST', `${API_BASE}${path}`);
    xhr.responseType = 'json';
    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable) onUploadProgress?.(event.loaded / event.total);
    };
    xhr.onload = () => {
      done();
      const body = xhr.response;
      if (xhr.status >= 200 && xhr.status < 300) {
        resolve(body);
      } else if (body?.error?.message) {
        reject(new ApiError(body.error.message, { code: body.error.code, status: xhr.status }));
      } else if (xhr.status >= 502 && xhr.status <= 504) {
        reject(new ApiError(OFFLINE_MESSAGE, { code: 'service_unavailable', status: xhr.status }));
      } else {
        reject(new ApiError(`Upload failed (${xhr.status}).`, { status: xhr.status }));
      }
    };
    xhr.onerror = () => {
      done();
      reject(new ApiError(OFFLINE_MESSAGE, { code: 'service_unavailable' }));
    };
    xhr.onabort = () => {
      done();
      reject(new DOMException('Upload cancelled.', 'AbortError'));
    };
    xhr.send(form);
  });
}

export function getTranscriptionJob(jobId, signal) {
  return request(`/api/transcribe/${encodeURIComponent(jobId)}`, { signal });
}

/** Cancels a job and asks the server to delete its temporary files. */
export function cancelTranscriptionJob(jobId) {
  return request(`/api/transcribe/${encodeURIComponent(jobId)}`, {
    method: 'DELETE',
    // Lets the request finish even if the page is being closed.
    keepalive: true,
  }).catch(() => {});
}

export function getTranscriptionOptions(signal) {
  return request('/api/transcription/options', { signal });
}
