import { memo, useCallback, useLayoutEffect, useRef, useState } from 'react';
import StyledCaption from './StyledCaption';
import { POSITION_PRESETS } from '../../data/captionTemplates';
import { useVideoTimeSource } from '../../hooks/useCaptionAnimator';

const SNAP = 0.015; // normalized distance for snapping to guides
const EDGE = 0.02; // keep captions this far (of the shorter side) from the frame edge
const DRAG_THRESHOLD = 4; // px before a press becomes a drag
const SNAP_Y = [...new Set([0.5, ...POSITION_PRESETS.map((p) => p.y)])];

const clamp = (value, min, max) => (max < min ? (min + max) / 2 : Math.min(max, Math.max(min, value)));
const round3 = (v) => Math.round(v * 1000) / 1000;

function Guides({ snapX, snapY, active }) {
  return (
    <div aria-hidden="true" className="pointer-events-none absolute inset-0 z-[4]">
      {/* Action-safe (5%) and title-safe (10%) areas */}
      <div className="absolute inset-[5%] rounded-sm border border-dashed border-white/25" />
      <div className="absolute inset-[10%] rounded-sm border border-dashed border-accent-300/35" />
      <span className="absolute top-[10%] left-[10%] mt-1 ml-1.5 text-[9px] font-medium tracking-wider text-accent-300/70 uppercase">
        Title safe
      </span>
      {/* Alignment guides */}
      <div
        className={`absolute top-0 bottom-0 left-1/2 w-px -translate-x-1/2 transition-colors ${
          snapX ? 'bg-accent-400' : active ? 'bg-white/15' : 'bg-white/10'
        }`}
      />
      {snapY !== null ? (
        <div className="absolute right-0 left-0 h-px bg-accent-400" style={{ top: `${snapY * 100}%` }} />
      ) : (
        <div className="absolute top-1/2 right-0 left-0 h-px bg-white/10" />
      )}
    </div>
  );
}

/** One positioned, optionally draggable caption or text overlay. */
const CaptionBox = memo(function CaptionBox({
  caption,
  style,
  stageRef,
  source,
  lang,
  interactive,
  isOverlay,
  selected,
  selectedWordIndex,
  onGuides,
  onSelect,
  onSelectWord,
  onMove,
}) {
  const boxRef = useRef(null);
  const dragRef = useRef(null);
  const [dragging, setDragging] = useState(false);
  const position = style.position;

  /** Places the box so its centre is at `pos`, clamped inside the frame. Returns the clamped normalized centre. */
  const place = useCallback(
    (pos) => {
      const stage = stageRef.current;
      const box = boxRef.current;
      if (!stage || !box || !pos) return pos;
      const W = stage.clientWidth;
      const H = stage.clientHeight;
      const w = box.offsetWidth;
      const h = box.offsetHeight;
      const pad = Math.min(W, H) * EDGE;
      const left = clamp(pos.x * W - w / 2, pad, W - w - pad);
      const top = clamp(pos.y * H - h / 2, pad, H - h - pad);
      box.style.left = `${left}px`;
      box.style.top = `${top}px`;
      return { x: (left + w / 2) / W, y: (top + h / 2) / H };
    },
    [stageRef],
  );

  // Re-place on every render and whenever the frame or box resizes (fonts loading, fullscreen…).
  useLayoutEffect(() => {
    if (!dragRef.current?.moved) place(position);
  });

  useLayoutEffect(() => {
    const stage = stageRef.current;
    const box = boxRef.current;
    if (!stage || !box) return undefined;
    const observer = new ResizeObserver(() => {
      if (!dragRef.current?.moved) place(position);
    });
    observer.observe(stage);
    observer.observe(box);
    return () => observer.disconnect();
  }, [place, position, stageRef]);

  const onPointerDown = (event) => {
    if (!interactive || event.button !== 0) return;
    event.stopPropagation();
    const box = boxRef.current;
    box.setPointerCapture(event.pointerId);
    dragRef.current = {
      pointerId: event.pointerId,
      startX: event.clientX,
      startY: event.clientY,
      left: box.offsetLeft,
      top: box.offsetTop,
      moved: false,
      pos: position,
      wordIndex: event.target.closest('[data-cc-word]')?.dataset.index ?? null,
    };
  };

  const onPointerMove = (event) => {
    const drag = dragRef.current;
    if (!drag || drag.pointerId !== event.pointerId) return;
    const dx = event.clientX - drag.startX;
    const dy = event.clientY - drag.startY;
    if (!drag.moved && Math.hypot(dx, dy) < DRAG_THRESHOLD) return;
    if (!drag.moved) setDragging(true);
    drag.moved = true;

    const stage = stageRef.current;
    const box = boxRef.current;
    let x = (drag.left + dx + box.offsetWidth / 2) / stage.clientWidth;
    let y = (drag.top + dy + box.offsetHeight / 2) / stage.clientHeight;

    const snapX = Math.abs(x - 0.5) < SNAP;
    if (snapX) x = 0.5;
    const snapTarget = SNAP_Y.find((target) => Math.abs(y - target) < SNAP);
    if (snapTarget !== undefined) y = snapTarget;

    drag.pos = place({ x, y });
    onGuides({ snapX, snapY: snapTarget ?? null });
  };

  const endDrag = (event) => {
    const drag = dragRef.current;
    if (!drag || drag.pointerId !== event.pointerId) return;
    dragRef.current = null;
    setDragging(false);
    onGuides(null);
    if (drag.moved) {
      onMove?.(caption.id, { x: round3(drag.pos.x), y: round3(drag.pos.y) });
    } else if (drag.wordIndex !== null) {
      onSelectWord?.(caption.id, Number(drag.wordIndex));
    } else {
      onSelect?.(caption.id);
    }
  };

  const onKeyDown = (event) => {
    const step = event.shiftKey ? 0.05 : 0.01;
    const deltas = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] };
    const delta = deltas[event.key];
    if (!delta || !position) return;
    event.preventDefault();
    event.stopPropagation();
    const next = place({ x: position.x + delta[0], y: position.y + delta[1] });
    onMove?.(caption.id, { x: round3(next.x), y: round3(next.y) });
  };

  const label = isOverlay ? 'Text overlay' : 'Caption';

  return (
    <div
      ref={boxRef}
      data-item-id={caption.id}
      data-kind={isOverlay ? 'overlay' : 'caption'}
      role={interactive ? 'group' : undefined}
      aria-label={interactive ? `${label} – drag to move, click a word to style it, arrow keys to nudge` : undefined}
      tabIndex={interactive ? 0 : undefined}
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={endDrag}
      onPointerCancel={endDrag}
      onKeyDown={interactive ? onKeyDown : undefined}
      className={`absolute touch-none outline-none ${isOverlay ? 'z-[6]' : 'z-[5]'} ${
        interactive
          ? `cc-interactive pointer-events-auto rounded-md ${dragging ? 'cursor-grabbing' : 'cursor-grab'} focus-visible:ring-2 focus-visible:ring-accent-400/70 ${
              selected && isOverlay ? 'ring-1 ring-sky-300/70 ring-offset-2 ring-offset-transparent' : ''
            }`
          : ''
      }`}
      style={{ width: 'max-content', maxWidth: `${style.maxWidth * 100}%`, textAlign: style.align }}
    >
      <StyledCaption
        caption={caption}
        style={style}
        source={source}
        lang={lang}
        selectedIndex={interactive ? selectedWordIndex : null}
      />
    </div>
  );
});

/**
 * Live styled captions and creative text overlays on top of the video.
 *
 * Position is stored normalized ({x, y} = centre as a fraction of the frame),
 * so it holds for any resolution or aspect ratio. Boxes are clamped so text
 * always stays inside the video.
 *
 * items: [{ caption, style }] – the active speech caption and any active
 * overlays (caption.kind === 'overlay'). When `interactive`, each can be
 * dragged (snapping to the centre line and preset heights), clicked to select
 * it, and its words clicked to style them.
 */
export default function CaptionOverlay({
  items,
  lang,
  videoRef,
  interactive = false,
  showGuides = false,
  selectedId = null,
  selectedWord = null, // { id, index }
  onSelect,
  onSelectWord,
  onMove,
}) {
  const stageRef = useRef(null);
  const [guides, setGuides] = useState(null); // { snapX, snapY } while dragging
  const source = useVideoTimeSource(videoRef);
  const onGuides = useCallback((g) => {
    setGuides((prev) => (g === null || prev === null || prev.snapX !== g.snapX || prev.snapY !== g.snapY ? g : prev));
  }, []);

  return (
    <div ref={stageRef} className="cc-stage pointer-events-none absolute inset-0">
      {(showGuides || guides) && <Guides snapX={guides?.snapX} snapY={guides?.snapY ?? null} active={Boolean(guides)} />}

      {items
        .filter(({ caption, style }) => style && caption?.text.trim())
        .map(({ caption, style }) => (
          <CaptionBox
            key={caption.id}
            caption={caption}
            style={style}
            stageRef={stageRef}
            source={source}
            lang={lang}
            interactive={interactive}
            isOverlay={caption.kind === 'overlay'}
            selected={caption.id === selectedId}
            selectedWordIndex={selectedWord && selectedWord.id === caption.id ? selectedWord.index : null}
            onGuides={onGuides}
            onSelect={onSelect}
            onSelectWord={onSelectWord}
            onMove={onMove}
          />
        ))}
    </div>
  );
}
