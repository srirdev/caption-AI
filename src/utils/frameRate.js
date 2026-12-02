/**
 * Estimates a video's frame rate by decoding a few frames of a muted,
 * detached <video> with requestVideoFrameCallback. Returns null when the
 * browser can't tell (no rVFC support, decode failure or timeout).
 */
export function estimateFrameRate(url, { frames = 16, timeoutMs = 4000 } = {}) {
  return new Promise((resolve) => {
    const video = document.createElement('video');
    if (!('requestVideoFrameCallback' in video)) {
      resolve(null);
      return;
    }
    video.muted = true;
    video.playsInline = true;
    video.preload = 'auto';
    const times = [];
    let done = false;

    const finish = (value) => {
      if (done) return;
      done = true;
      clearTimeout(timer);
      video.pause();
      video.removeAttribute('src');
      video.load();
      resolve(value);
    };
    const timer = setTimeout(() => finish(null), timeoutMs);

    const onFrame = (_now, metadata) => {
      times.push(metadata.mediaTime);
      if (times.length >= frames) {
        const deltas = times.slice(1).map((t, i) => t - times[i]).filter((d) => d > 0.001).sort((a, b) => a - b);
        const median = deltas[Math.floor(deltas.length / 2)];
        finish(median ? Math.round((1 / median) * 100) / 100 : null);
      } else {
        video.requestVideoFrameCallback(onFrame);
      }
    };

    video.addEventListener('error', () => finish(null), { once: true });
    video.src = url;
    video.requestVideoFrameCallback(onFrame);
    video.play().catch(() => finish(null));
  });
}
