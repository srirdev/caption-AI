import { useCallback, useEffect, useLayoutEffect, useMemo, useRef } from 'react';
import { computeCaptionFrame } from '../utils/captionAnimation';

/**
 * A time source drives caption animation.
 * { now(): seconds, settled(): boolean, subscribe(onTick): unsubscribe }
 * `settled` is true while time is not moving (paused) – captions are then
 * shown fully revealed so they can be styled.
 * `onTick` is called every frame while time is moving and on discrete jumps.
 */

/** Time source backed by a <video> element (via a ref). */
export function useVideoTimeSource(videoRef) {
  return useMemo(
    () => ({
      now: () => videoRef.current?.currentTime ?? 0,
      settled: () => videoRef.current?.paused ?? true,
      subscribe(onTick) {
        const video = videoRef.current;
        if (!video) return () => {};
        let frame = null;
        const loop = () => {
          onTick();
          frame = video.paused || video.ended ? null : requestAnimationFrame(loop);
        };
        const start = () => {
          if (frame === null) frame = requestAnimationFrame(loop);
        };
        const events = ['seeked', 'seeking', 'timeupdate', 'pause', 'play'];
        video.addEventListener('play', start);
        events.forEach((name) => video.addEventListener(name, onTick));
        if (!video.paused) start();
        return () => {
          if (frame !== null) cancelAnimationFrame(frame);
          video.removeEventListener('play', start);
          events.forEach((name) => video.removeEventListener(name, onTick));
        };
      },
    }),
    [videoRef],
  );
}

/**
 * Looping clock for template / animation previews. Runs only while `playing`;
 * when stopped it rests at `restTime` (fully revealed state).
 */
export function useLoopTimeSource(playing, loopLength, restTime) {
  const startRef = useRef(0);
  const listenersRef = useRef(new Set());
  const playingRef = useRef(playing);
  playingRef.current = playing;

  const source = useMemo(
    () => ({
      now: () => (playingRef.current ? ((performance.now() - startRef.current) / 1000) % loopLength : restTime),
      settled: () => !playingRef.current,
      subscribe(onTick) {
        listenersRef.current.add(onTick);
        return () => listenersRef.current.delete(onTick);
      },
    }),
    [loopLength, restTime],
  );

  useEffect(() => {
    const notify = () => listenersRef.current.forEach((fn) => fn());
    if (!playing) {
      notify();
      return undefined;
    }
    startRef.current = performance.now();
    let frame = requestAnimationFrame(function loop() {
      notify();
      frame = requestAnimationFrame(loop);
    });
    return () => cancelAnimationFrame(frame);
  }, [playing]);

  return source;
}

/**
 * Applies animation frames straight to the DOM under `rootRef` (no React
 * re-renders during playback).
 *
 * model: { span: {start, end}, words: [{start, end, graphemes}], style }
 * DOM contract (see StyledCaption): [data-cc-anim] wrapper, [data-cc-word]
 * elements in token order, and [data-cc-ch] grapheme spans for typewriter.
 */
export function useCaptionAnimator(rootRef, source, model) {
  const modelRef = useRef(model);
  modelRef.current = model;

  const apply = useCallback(() => {
    const root = rootRef.current;
    const current = modelRef.current;
    if (!root || !current || !source) return;

    const frame = computeCaptionFrame(source.now(), current.span, current.words, current.style, source.settled());
    const wrapper = root.querySelector('[data-cc-anim]');
    if (wrapper) {
      wrapper.style.opacity = String(frame.opacity);
      wrapper.style.transform = frame.transform;
    }

    const wordEls = root.querySelectorAll('[data-cc-word]');
    frame.words.forEach((wf, i) => {
      const el = wordEls[i];
      if (!el) return;
      if (wf.state) el.dataset.state = wf.state;
      else delete el.dataset.state;
      el.style.opacity = wf.opacity === 1 ? '' : String(wf.opacity);
      el.style.translate = wf.translate ? `0 ${wf.translate.toFixed(3)}em` : '';
      if (wf.chars !== null) {
        el.querySelectorAll('[data-cc-ch]').forEach((ch, c) => {
          ch.style.visibility = c < wf.chars ? '' : 'hidden';
        });
      }
    });
  }, [rootRef, source]);

  // Apply synchronously after every render so new captions never flash unstyled.
  useLayoutEffect(() => {
    apply();
  });

  useEffect(() => source?.subscribe(apply), [source, apply]);
}
