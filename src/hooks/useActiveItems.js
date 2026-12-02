import { useEffect, useRef, useState } from 'react';

const EMPTY = [];

/**
 * Ids of the items (e.g. text overlays) visible at the video's current time.
 * Unlike captions, several overlays may be visible at once.
 *
 * Reads video.currentTime every animation frame while playing (and on seek)
 * but only re-renders when the set of visible ids changes.
 */
export function useActiveItems(videoRef, items) {
  const [activeIds, setActiveIds] = useState(EMPTY);
  const itemsRef = useRef(items);
  const keyRef = useRef('');

  const evaluate = () => {
    const video = videoRef.current;
    if (!video) return;
    const t = video.currentTime;
    const ids = itemsRef.current.filter((item) => item.start <= t && t < item.end).map((item) => item.id);
    const key = ids.join('|');
    if (key !== keyRef.current) {
      keyRef.current = key;
      setActiveIds(ids.length ? ids : EMPTY);
    }
  };

  useEffect(() => {
    itemsRef.current = items;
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
    const events = ['seeked', 'seeking', 'timeupdate', 'loadedmetadata', 'emptied'];
    video.addEventListener('play', startLoop);
    events.forEach((name) => video.addEventListener(name, evaluate));
    if (!video.paused) startLoop();
    evaluate();
    return () => {
      if (frame !== null) cancelAnimationFrame(frame);
      video.removeEventListener('play', startLoop);
      events.forEach((name) => video.removeEventListener(name, evaluate));
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [videoRef]);

  return activeIds;
}
