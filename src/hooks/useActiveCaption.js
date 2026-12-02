import { useEffect, useRef, useState } from 'react';
import { findActiveCaption } from '../utils/captionUtils';

/**
 * Tracks which caption is visible at the video's current time.
 *
 * Reads `video.currentTime` on every animation frame while playing (and on
 * seek while paused) but only triggers a React update when the active
 * caption actually changes, so playback doesn't re-render the editor.
 */
export function useActiveCaption(videoRef, captions) {
  const [activeId, setActiveId] = useState(null);
  const captionsRef = useRef(captions);
  const activeIdRef = useRef(null);

  const evaluate = () => {
    const video = videoRef.current;
    if (!video) return;
    const id = findActiveCaption(captionsRef.current, video.currentTime)?.id ?? null;
    if (id !== activeIdRef.current) {
      activeIdRef.current = id;
      setActiveId(id);
    }
  };

  // Re-evaluate immediately when captions are edited (e.g. timestamps change).
  useEffect(() => {
    captionsRef.current = captions;
    evaluate();
  });

  useEffect(() => {
    const video = videoRef.current;
    if (!video) return undefined;
    let frame = null;

    const loop = () => {
      evaluate();
      frame = video.paused || video.ended ? null : requestAnimationFrame(loop);
    };
    const startLoop = () => {
      if (frame === null) frame = requestAnimationFrame(loop);
    };

    const events = ['play', 'seeked', 'seeking', 'timeupdate', 'loadedmetadata', 'emptied'];
    video.addEventListener('play', startLoop);
    events.slice(1).forEach((name) => video.addEventListener(name, evaluate));
    if (!video.paused) startLoop();
    evaluate();

    return () => {
      if (frame !== null) cancelAnimationFrame(frame);
      video.removeEventListener('play', startLoop);
      events.slice(1).forEach((name) => video.removeEventListener(name, evaluate));
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [videoRef]);

  return activeId;
}
