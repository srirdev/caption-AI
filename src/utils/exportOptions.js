// Export settings. Keep in sync with backend/app/render/service.py.

export const RESOLUTIONS = [
  { id: '480p', label: '480p', short: 480 },
  { id: '720p', label: '720p', short: 720 },
  { id: '1080p', label: '1080p', short: 1080 },
  { id: 'original', label: 'Original', short: null },
];

export const ASPECTS = [
  { id: 'original', label: 'Original', ratio: null },
  { id: '9:16', label: '9:16', ratio: 9 / 16, hint: 'Reels, Shorts, TikTok' },
  { id: '16:9', label: '16:9', ratio: 16 / 9, hint: 'YouTube, landscape' },
  { id: '1:1', label: '1:1', ratio: 1, hint: 'Square feed posts' },
];

export const FRAME_RATES = [
  { id: 'original', label: 'Original' },
  { id: '24', label: '24 fps' },
  { id: '30', label: '30 fps' },
  { id: '60', label: '60 fps' },
];

// Backed by x264 CRF 23 / 20 / 17 on the server.
export const QUALITIES = [
  { id: 'standard', label: 'Standard', detail: 'Smaller file, faster' },
  { id: 'high', label: 'High', detail: 'Recommended' },
  { id: 'maximum', label: 'Maximum', detail: 'Largest file, slower' },
];

export const FIT_MODES = [
  { id: 'crop', label: 'Fill', detail: 'Trims the edges' },
  { id: 'fit', label: 'Fit', detail: 'Adds black bars' },
];

export const MIN_SOURCE_FPS_FOR_60 = 50;

export const DEFAULT_EXPORT_SETTINGS = { resolution: 'original', aspect: 'original', fps: 'original', quality: 'high', fit: 'crop' };

const even = (value) => Math.max(2, Math.round(value / 2) * 2);

/** Output frame size. Mirrors output_size() in backend/app/render/service.py. */
export function outputSize(width, height, resolution, aspect) {
  let short = RESOLUTIONS.find((r) => r.id === resolution)?.short ?? null;
  const aspectRatio = ASPECTS.find((a) => a.id === aspect)?.ratio ?? null;
  const ratio = aspectRatio ?? width / height;
  if (short === null) {
    if (aspectRatio === null) return { width: even(width), height: even(height) };
    short = Math.min(width, height);
  }
  return ratio >= 1 ? { width: even(short * ratio), height: even(short) } : { width: even(short), height: even(short / ratio) };
}

export function isUpscaled(source, output) {
  return output.width * output.height > source.width * source.height * 1.01;
}
