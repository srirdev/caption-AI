import { useEffect, useRef } from 'react';
import { formatTimestamp } from '../../utils/captionUtils';

/**
 * Precise current playback time. Updates the text node directly from
 * video.currentTime on each animation frame, without React re-renders.
 */
export default function PlaybackClock({ videoRef, duration }) {
  const textRef = useRef(null);

  useEffect(() => {
    const video = videoRef.current;
    if (!video) return undefined;
    let frame = null;

    const render = () => {
      if (textRef.current) textRef.current.textContent = formatTimestamp(video.currentTime);
    };
    const loop = () => {
      render();
      frame = video.paused || video.ended ? null : requestAnimationFrame(loop);
    };
    const onPlay = () => {
      if (frame === null) frame = requestAnimationFrame(loop);
    };

    video.addEventListener('play', onPlay);
    video.addEventListener('seeked', render);
    video.addEventListener('timeupdate', render);
    render();

    return () => {
      if (frame !== null) cancelAnimationFrame(frame);
      video.removeEventListener('play', onPlay);
      video.removeEventListener('seeked', render);
      video.removeEventListener('timeupdate', render);
    };
  }, [videoRef]);

  return (
    <div className="flex items-baseline gap-1.5 font-mono tabular-nums">
      <span ref={textRef} className="text-lg font-semibold text-white" aria-label="Current time">
        0:00.00
      </span>
      <span className="text-xs text-zinc-500">/ {formatTimestamp(duration)}</span>
    </div>
  );
}
