import { memo, useEffect, useMemo, useRef, useState } from 'react';
import { Minus, Plus } from 'lucide-react';
import { formatDuration } from '../../utils/videoUtils';

const ZOOMS = [12, 24, 48, 96]; // pixels per second
const TRACK_LABEL_WIDTH = 72;

function tickStep(pxPerSecond) {
  // Aim for a label roughly every 80 px.
  return [1, 2, 5, 10, 15, 30, 60, 120, 300].find((s) => s * pxPerSecond >= 80) ?? 600;
}

const Block = memo(function Block({ item, pxPerSecond, selected, kind, onSelect }) {
  const left = item.start * pxPerSecond;
  const width = Math.max(4, (item.end - item.start) * pxPerSecond);
  const tone =
    kind === 'text'
      ? selected
        ? 'border-sky-300 bg-sky-400/40 text-white'
        : 'border-sky-400/30 bg-sky-400/15 text-sky-100 hover:bg-sky-400/25'
      : selected
        ? 'border-accent-300 bg-accent-500/45 text-white'
        : 'border-accent-400/30 bg-accent-500/20 text-violet-100 hover:bg-accent-500/30';
  return (
    <button
      type="button"
      onClick={(e) => {
        e.stopPropagation();
        onSelect(item);
      }}
      aria-pressed={selected}
      title={item.text || 'Empty'}
      className={`absolute top-1 bottom-1 cursor-pointer overflow-hidden rounded-md border px-1.5 text-left text-[11px] leading-[26px] whitespace-nowrap transition-colors ${tone}`}
      style={{ left, width }}
    >
      {item.text || '…'}
    </button>
  );
});

/**
 * Horizontal timeline: a Captions track (speech) and a Text track (creative overlays),
 * with a playhead that follows the video. Click a block to select it, or empty space to seek.
 */
export default function Timeline({ captions, overlays, duration, videoRef, selectedId, onSelect }) {
  const [zoom, setZoom] = useState(1);
  const pxPerSecond = ZOOMS[zoom];
  const total = Math.max(duration || 0, ...captions.map((c) => c.end), ...overlays.map((o) => o.end), 1);
  const width = Math.ceil(total * pxPerSecond);
  const scrollRef = useRef(null);
  const playheadRef = useRef(null);

  const ticks = useMemo(() => {
    const step = tickStep(pxPerSecond);
    return Array.from({ length: Math.floor(total / step) + 1 }, (_, i) => i * step);
  }, [total, pxPerSecond]);

  // Playhead follows the video without re-rendering React on every frame.
  useEffect(() => {
    const video = videoRef.current;
    if (!video) return undefined;
    let frame = null;
    const render = () => {
      const x = video.currentTime * pxPerSecond;
      if (playheadRef.current) playheadRef.current.style.transform = `translateX(${x}px)`;
      const scroller = scrollRef.current;
      if (scroller && !video.paused) {
        const view = scroller.clientWidth - TRACK_LABEL_WIDTH;
        if (x < scroller.scrollLeft || x > scroller.scrollLeft + view - 40) scroller.scrollLeft = Math.max(0, x - view / 3);
      }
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
  }, [videoRef, pxPerSecond]);

  const seekFromEvent = (event) => {
    const rect = event.currentTarget.getBoundingClientRect();
    const time = Math.min(total, Math.max(0, (event.clientX - rect.left) / pxPerSecond));
    if (videoRef.current) videoRef.current.currentTime = time;
  };

  const tracks = [
    { id: 'captions', label: 'Captions', items: captions },
    { id: 'text', label: 'Text', items: overlays },
  ];

  return (
    <section className="glass-panel mt-3 overflow-hidden rounded-2xl" aria-label="Timeline">
      <div className="flex items-center justify-between border-b border-white/[0.06] px-3 py-1.5">
        <h2 className="text-xs font-semibold text-zinc-300">Timeline</h2>
        <div className="flex items-center gap-1">
          <button type="button" className="icon-btn size-7" onClick={() => setZoom((z) => Math.max(0, z - 1))} disabled={zoom === 0} aria-label="Zoom out" title="Zoom out">
            <Minus className="size-3.5" />
          </button>
          <button type="button" className="icon-btn size-7" onClick={() => setZoom((z) => Math.min(ZOOMS.length - 1, z + 1))} disabled={zoom === ZOOMS.length - 1} aria-label="Zoom in" title="Zoom in">
            <Plus className="size-3.5" />
          </button>
        </div>
      </div>

      <div className="flex">
        <div className="shrink-0 border-r border-white/[0.06] bg-ink-900/40 text-[11px] font-medium text-zinc-500" style={{ width: TRACK_LABEL_WIDTH }}>
          <div className="h-6" />
          {tracks.map((t) => (
            <div key={t.id} className="flex h-9 items-center px-3">
              {t.label}
            </div>
          ))}
        </div>

        <div ref={scrollRef} className="min-w-0 flex-1 overflow-x-auto [scrollbar-width:thin]">
          <div className="relative" style={{ width }} onClick={seekFromEvent}>
            {/* Ruler */}
            <div className="relative h-6 cursor-pointer border-b border-white/[0.06]">
              {ticks.map((t) => (
                <span key={t} className="absolute top-0 h-full border-l border-white/10 pl-1 font-mono text-[10px] leading-6 text-zinc-500" style={{ left: t * pxPerSecond }}>
                  {formatDuration(t)}
                </span>
              ))}
            </div>
            {tracks.map((t) => (
              <div key={t.id} className="relative h-9 cursor-pointer border-b border-white/[0.04] last:border-b-0">
                {t.items.map((item) => (
                  <Block key={item.id} item={item} kind={t.id} pxPerSecond={pxPerSecond} selected={item.id === selectedId} onSelect={onSelect} />
                ))}
              </div>
            ))}
            <div ref={playheadRef} aria-hidden="true" className="pointer-events-none absolute top-0 bottom-0 left-0 w-px bg-white shadow-[0_0_6px_rgba(255,255,255,0.8)]">
              <span className="absolute -top-px -left-[5px] size-[11px] rounded-full bg-white" />
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
