export const MAX_FILE_SIZE = 500 * 1024 * 1024; // 500 MB

export const SUPPORTED_FORMATS = [
  { label: 'MP4', extension: 'mp4', mimeTypes: ['video/mp4'] },
  { label: 'MOV', extension: 'mov', mimeTypes: ['video/quicktime'] },
  { label: 'WEBM', extension: 'webm', mimeTypes: ['video/webm'] },
  { label: 'WAV', extension: 'wav', mimeTypes: ['audio/wav'] },
  { label: 'MP3', extension: 'mp3', mimeTypes: ['audio/mpeg'] },
  { label: 'FLAC', extension: 'flac', mimeTypes: ['audio/flac'] },
  { label: 'M4A', extension: 'm4a', mimeTypes: ['audio/mp4'] },
];

/** Value for the `accept` attribute of the file input. */
export const ACCEPT_ATTRIBUTE = SUPPORTED_FORMATS.flatMap((f) => [
  ...f.mimeTypes,
  `.${f.extension}`,
]).join(',');

const READ_CHUNK_SIZE = 8 * 1024 * 1024;
const METADATA_TIMEOUT_MS = 20000;

export function getFileExtension(name = '') {
  const index = name.lastIndexOf('.');
  return index === -1 ? '' : name.slice(index + 1).toLowerCase();
}

export function getFormatLabel(file) {
  const ext = getFileExtension(file?.name);
  const byExt = SUPPORTED_FORMATS.find((f) => f.extension === ext);
  if (byExt) return byExt.label;
  const byMime = SUPPORTED_FORMATS.find((f) => f.mimeTypes.includes(file?.type));
  return byMime ? byMime.label : ext.toUpperCase() || 'Unknown';
}

/**
 * Validates a file's type and size before any reading happens.
 * Some operating systems report an empty MIME type for .mov files, so the
 * extension is accepted as a fallback.
 */
export function validateVideoFile(file) {
  if (!file) {
    return { valid: false, error: 'No file was selected.' };
  }

  const ext = getFileExtension(file.name);
  const matchesExtension = SUPPORTED_FORMATS.some((f) => f.extension === ext);
  const matchesMime = SUPPORTED_FORMATS.some((f) => f.mimeTypes.includes(file.type));

  if (!matchesExtension && !matchesMime) {
    const shown = ext ? `.${ext}` : file.type || 'this file type';
    return {
      valid: false,
      error: `Unsupported file type (${shown}). Choose MP4, MOV, WebM, WAV, MP3, FLAC or M4A.`,
    };
  }

  if (file.size === 0) {
    return { valid: false, error: 'This file is empty. Please choose another video.' };
  }

  if (file.size > MAX_FILE_SIZE) {
    return {
      valid: false,
      error: `This video is ${formatFileSize(file.size)}. The maximum size is ${formatFileSize(MAX_FILE_SIZE)}.`,
    };
  }

  return { valid: true, error: null };
}

const MP4_ATOMS = ['ftyp', 'moov', 'mdat', 'free', 'skip', 'wide', 'pnot'];

/** Checks the file's leading bytes for an MP4/QuickTime or WebM signature. */
function hasVideoSignature(bytes) {
  if (bytes.length < 12) return false;
  const isWebm =
    bytes[0] === 0x1a && bytes[1] === 0x45 && bytes[2] === 0xdf && bytes[3] === 0xa3;
  const atom = String.fromCharCode(bytes[4], bytes[5], bytes[6], bytes[7]);
  const signature = String.fromCharCode(...bytes.slice(0, 4));
  return isWebm || MP4_ATOMS.includes(atom) || signature === 'fLaC' || signature.startsWith('ID3') ||
    (signature === 'RIFF' && String.fromCharCode(...bytes.slice(8, 12)) === 'WAVE') ||
    (bytes[0] === 255 && (bytes[1] & 224) === 224);
}

function createAbortError() {
  return new DOMException('Processing was cancelled.', 'AbortError');
}

/**
 * Reads the file locally in chunks so we can report real progress and verify
 * the file is readable. Nothing is sent over the network.
 */
export async function readFileLocally(file, { onProgress, signal } = {}) {
  let offset = 0;

  while (offset < file.size) {
    if (signal?.aborted) throw createAbortError();

    const end = Math.min(offset + READ_CHUNK_SIZE, file.size);
    const buffer = await file.slice(offset, end).arrayBuffer();

    if (offset === 0 && !hasVideoSignature(new Uint8Array(buffer, 0, Math.min(16, buffer.byteLength)))) {
      throw new Error("This file doesn't look like a valid video. It may be corrupted or renamed.");
    }

    offset = end;
    onProgress?.(offset / file.size);
  }
}

/**
 * Loads duration and dimensions from an object URL using a detached
 * <video> element.
 */
export function readVideoMetadata(url, { signal, audioOnly = false } = {}) {
  return new Promise((resolve, reject) => {
    const video = document.createElement('video');
    video.preload = 'metadata';
    video.muted = true;

    let settled = false;
    const timer = setTimeout(
      () => finish(new Error('Reading the video took too long. Please try another file.')),
      METADATA_TIMEOUT_MS,
    );

    function cleanup() {
      clearTimeout(timer);
      signal?.removeEventListener('abort', onAbort);
      video.removeAttribute('src');
      video.load();
    }

    function finish(error, value) {
      if (settled) return;
      settled = true;
      cleanup();
      error ? reject(error) : resolve(value);
    }

    function onAbort() {
      finish(createAbortError());
    }

    function resolveWithMetadata() {
      if (!audioOnly && (!video.videoWidth || !video.videoHeight)) {
        finish(new Error('No video track was found in this file.'));
        return;
      }
      finish(null, {
        duration: Number.isFinite(video.duration) ? video.duration : null,
        audioOnly,
        width: audioOnly ? 1280 : video.videoWidth,
        height: audioOnly ? 720 : video.videoHeight,
      });
    }

    video.addEventListener('loadedmetadata', () => {
      if (Number.isFinite(video.duration)) {
        resolveWithMetadata();
        return;
      }
      // Some WebM files (e.g. from MediaRecorder) report an infinite duration
      // until the browser seeks to the end.
      video.addEventListener('durationchange', resolveWithMetadata, { once: true });
      video.currentTime = Number.MAX_SAFE_INTEGER;
    });

    video.addEventListener('error', () => {
      finish(
        new Error(
          "Your browser can't play this video. Try exporting it as an H.264 MP4 and uploading again.",
        ),
      );
    });

    signal?.addEventListener('abort', onAbort);
    video.src = url;
  });
}

export function formatFileSize(bytes) {
  if (!Number.isFinite(bytes) || bytes <= 0) return '0 B';
  const units = ['B', 'KB', 'MB', 'GB'];
  const exponent = Math.min(Math.floor(Math.log(bytes) / Math.log(1024)), units.length - 1);
  const value = bytes / 1024 ** exponent;
  return `${value.toFixed(value >= 100 || exponent === 0 ? 0 : 1)} ${units[exponent]}`;
}

export function formatDuration(seconds) {
  if (!Number.isFinite(seconds) || seconds < 0) return '--:--';
  const total = Math.floor(seconds);
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  const pad = (n) => String(n).padStart(2, '0');
  return h > 0 ? `${h}:${pad(m)}:${pad(s)}` : `${m}:${pad(s)}`;
}

function gcd(a, b) {
  return b === 0 ? a : gcd(b, a % b);
}

/** Returns orientation and a simplified ratio, e.g. { orientation: 'Portrait', ratio: '9:16' }. */
export function getAspectInfo(width, height) {
  if (!width || !height) return { orientation: 'Unknown', ratio: '—' };

  const ratio = width / height;
  const orientation =
    Math.abs(ratio - 1) < 0.02 ? 'Square' : ratio > 1 ? 'Landscape' : 'Portrait';

  const common = [
    [16, 9], [9, 16], [1, 1], [4, 3], [3, 4], [4, 5], [5, 4], [21, 9], [3, 2], [2, 3],
  ];
  const match = common.find(([w, h]) => Math.abs(ratio - w / h) < 0.015);
  if (match) return { orientation, ratio: `${match[0]}:${match[1]}` };

  const divisor = gcd(width, height);
  return { orientation, ratio: `${width / divisor}:${height / divisor}` };
}
