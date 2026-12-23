import { forwardRef, useCallback, useEffect, useImperativeHandle, useRef, useState } from 'react';
import { Maximize, Pause, Play, Volume2, VolumeX } from 'lucide-react';
import { formatDuration } from '../utils/videoUtils';

/**
 * HTML5 video with custom controls. The frame is sized from the video's own
 * dimensions so portrait, landscape and square videos are never stretched.
 *
 * Playback time is written to the DOM through refs rather than React state,
 * so playing the video does not re-render the player or its parents.
 * The forwarded ref points at the underlying <video> element. `children`
 * are rendered on top of the video (e.g. a caption overlay).
 *
 * With `controlsBelow`, the control bar sits under the frame instead of over
 * it, leaving the whole canvas unobstructed (used by the caption editor).
 */
const VideoPlayer = forwardRef(function VideoPlayer(
  { src, width, height, duration: knownDuration, maxHeight = '62vh', controlsBelow = false, slowPreview = false, children },
  forwardedRef,
) {
  const videoRef = useRef(null);
  const frameRef = useRef(null);
  const seekRef = useRef(null);
  const timeRef = useRef(null);
  const [isPlaying, setIsPlaying] = useState(false);
  const [isMuted, setIsMuted] = useState(false);
  const [duration, setDuration] = useState(knownDuration ?? 0);

  useEffect(() => {
    const video = videoRef.current;
    video.defaultPlaybackRate = video.playbackRate = slowPreview ? 0.5 : 1;
  }, [src, slowPreview]);

  useImperativeHandle(forwardedRef, () => videoRef.current, []);

  const syncTime = useCallback(() => {
    const video = videoRef.current;
    if (!video) return;
    const total = Number.isFinite(video.duration) ? video.duration : duration;
    if (timeRef.current) timeRef.current.textContent = formatDuration(video.currentTime);
    if (seekRef.current) {
      seekRef.current.value = String(Math.min(video.currentTime, total || 0));
      seekRef.current.style.setProperty('--progress', `${total ? (video.currentTime / total) * 100 : 0}%`);
    }
  }, [duration]);

  // Reset playback UI when the source changes (e.g. after Replace Video).
  useEffect(() => {
    setIsPlaying(false);
    setDuration(knownDuration ?? 0);
  }, [src, knownDuration]);

  useEffect(() => {
    syncTime();
  }, [syncTime]);

  const togglePlay = () => {
    const video = videoRef.current;
    if (!video) return;
    if (video.paused || video.ended) {
      video.play().catch(() => setIsPlaying(false));
    } else {
      video.pause();
    }
  };

  const toggleMute = () => {
    const video = videoRef.current;
    if (!video) return;
    video.muted = !video.muted;
    setIsMuted(video.muted);
  };

  const handleSeek = (event) => {
    const video = videoRef.current;
    if (!video) return;
    video.currentTime = Number(event.target.value);
    syncTime();
  };

  const enterFullscreen = () => {
    const frame = frameRef.current;
    if (!frame) return;
    if (document.fullscreenElement) document.exitFullscreen();
    else frame.requestFullscreen?.();
  };

  const handleKeyDown = (event) => {
    if (event.target.tagName === 'INPUT') return;
    if (event.key === ' ' || event.key === 'k') {
      event.preventDefault();
      togglePlay();
    }
  };

  const hasSize = width > 0 && height > 0;

  const sizeStyle = hasSize
    ? { aspectRatio: `${width} / ${height}`, width: `min(100%, calc(${maxHeight} * ${width / height}))` }
    : { width: '100%', aspectRatio: '16 / 9' };

  const controls = (
    <div
      className={
        controlsBelow
          ? 'mt-2 rounded-xl border border-white/[0.06] bg-ink-900/60 px-3 pt-3 pb-2'
          : `absolute inset-x-0 bottom-0 z-10 bg-linear-to-t from-black/85 via-black/40 to-transparent px-3 pt-10 pb-2.5 transition-opacity duration-300 sm:px-4 ${
              isPlaying ? 'opacity-0 group-hover/player:opacity-100 group-focus-within/player:opacity-100' : 'opacity-100'
            }`
      }
    >
      <input
        ref={seekRef}
        type="range"
        min={0}
        max={duration || 0}
        step="any"
        defaultValue={0}
        onInput={handleSeek}
        aria-label="Seek"
        className="seek-range block w-full"
      />
      <div className="mt-2 flex items-center gap-1 text-white">
        <button
          type="button"
          onClick={togglePlay}
          className="flex size-8 cursor-pointer items-center justify-center rounded-lg transition-colors hover:bg-white/10"
          aria-label={isPlaying ? 'Pause' : 'Play'}
        >
          {isPlaying ? <Pause className="size-4 fill-white" /> : <Play className="size-4 fill-white" />}
        </button>
        <button
          type="button"
          onClick={toggleMute}
          className="flex size-8 cursor-pointer items-center justify-center rounded-lg transition-colors hover:bg-white/10"
          aria-label={isMuted ? 'Unmute' : 'Mute'}
        >
          {isMuted ? <VolumeX className="size-4" /> : <Volume2 className="size-4" />}
        </button>
        <span className="ml-1 text-xs font-medium tabular-nums text-zinc-200">
          <span ref={timeRef}>0:00</span>{' '}
          <span className="text-zinc-500">/ {formatDuration(duration)}</span>
        </span>
        <button
          type="button"
          onClick={enterFullscreen}
          className="ml-auto flex size-8 cursor-pointer items-center justify-center rounded-lg transition-colors hover:bg-white/10"
          aria-label="Toggle fullscreen"
        >
          <Maximize className="size-4" />
        </button>
      </div>
    </div>
  );

  const frame = (
    <div
      ref={frameRef}
      tabIndex={0}
      onKeyDown={handleKeyDown}
      className="group/player relative mx-auto overflow-hidden rounded-2xl bg-black ring-1 ring-white/[0.08] outline-none focus-visible:ring-accent-400/60"
      style={controlsBelow ? { ...sizeStyle, width: '100%' } : sizeStyle}
    >
      <video
        ref={videoRef}
        src={src}
        playsInline
        preload="metadata"
        onClick={togglePlay}
        onPlay={() => setIsPlaying(true)}
        onPause={() => setIsPlaying(false)}
        onEnded={() => setIsPlaying(false)}
        onTimeUpdate={syncTime}
        onSeeked={syncTime}
        onLoadedMetadata={(e) => {
          if (Number.isFinite(e.currentTarget.duration)) setDuration(e.currentTarget.duration);
          if (slowPreview) {
            const video = e.currentTarget;
            video.playbackRate = 0.5;
            video.muted = true;
            setIsMuted(true);
            video.play().catch(() => setIsPlaying(false));
          }
        }}
        className="absolute inset-0 size-full cursor-pointer object-contain"
      />

      {children}
      {slowPreview && <span className="pointer-events-none absolute top-2 right-2 rounded bg-black/70 px-2 py-1 text-xs text-white">0.5×</span>}

      {/* Centre play button */}
      {!controlsBelow && (
        <button
          type="button"
          onClick={togglePlay}
          aria-label={isPlaying ? 'Pause' : 'Play'}
          className={`absolute top-1/2 left-1/2 flex size-16 -translate-x-1/2 -translate-y-1/2 cursor-pointer items-center justify-center rounded-full border border-white/20 bg-black/40 text-white backdrop-blur-md transition-all duration-300 hover:scale-105 hover:bg-black/60 ${
            isPlaying ? 'pointer-events-none scale-90 opacity-0' : 'opacity-100'
          }`}
        >
          <Play className="ml-1 size-7 fill-white" />
        </button>
      )}

      {!controlsBelow && controls}
    </div>
  );

  if (!controlsBelow) return frame;
  return (
    <div className="mx-auto" style={{ width: sizeStyle.width }}>
      {frame}
      {controls}
    </div>
  );
});

export default VideoPlayer;
