import { memo, useEffect, useRef } from 'react';
import { formatTimestamp, isEdited } from '../../utils/captionUtils';
import { textTypeLabel } from '../../data/creativeOptions';
import { needsAudioReview } from '../../utils/captionReview';

const USER_SCROLL_PAUSE_MS = 2500;

const CaptionRow = memo(function CaptionRow({ caption, index, isActive, isSelected, lang, onSelect }) {
  const edited = isEdited(caption);
  const isOverlay = caption.kind === 'overlay';
  const empty = !caption.text.trim();

  return (
    <li data-caption-id={caption.id}>
      <button
        type="button"
        onClick={() => onSelect(caption)}
        aria-current={isActive ? 'true' : undefined}
        aria-pressed={isSelected}
        className={`group relative flex w-full cursor-pointer gap-3 rounded-2xl border px-3.5 py-3 text-left transition-all duration-200 ${
          isSelected
            ? 'border-accent-400/40 bg-accent-500/[0.08]'
            : isActive
              ? 'border-white/[0.12] bg-white/[0.05]'
              : 'border-transparent hover:border-white/[0.08] hover:bg-white/[0.03]'
        }`}
      >
        <span
          aria-hidden="true"
          className={`absolute top-3 bottom-3 left-0 w-[3px] rounded-full transition-all duration-200 ${
            isActive ? 'bg-accent-400 shadow-[0_0_12px_rgba(167,139,250,0.8)]' : 'bg-transparent'
          }`}
        />
        <span className="w-6 shrink-0 pt-0.5 text-right text-[11px] font-medium text-zinc-600 tabular-nums">
          {index + 1}
        </span>
        <span className="min-w-0 flex-1">
          <span className="flex flex-wrap items-center gap-x-2 gap-y-1">
            <span
              className={`font-mono text-[11px] tabular-nums ${isActive ? 'text-accent-300' : 'text-zinc-500'}`}
            >
              {formatTimestamp(caption.start)} → {formatTimestamp(caption.end)}
            </span>
            {isOverlay && (
              <span className="rounded bg-sky-400/15 px-1.5 py-px text-[10px] font-semibold text-sky-200">
                Text · {textTypeLabel(caption.category)}
              </span>
            )}
            {!isOverlay && caption.source === 'manual' && (
              <span className="rounded bg-sky-400/10 px-1.5 py-px text-[10px] font-medium text-sky-300">Manual</span>
            )}
            {!isOverlay && caption.source === 'reviewed' && (
              <span className="rounded bg-emerald-400/10 px-1.5 py-px text-[10px] font-medium text-emerald-300">Reviewed</span>
            )}
            {caption.styling && (
              <span className="rounded bg-accent-500/15 px-1.5 py-px text-[10px] font-medium text-accent-300">Styled</span>
            )}
            {!isOverlay && needsAudioReview(caption) && (
              <span className="rounded bg-amber-400/10 px-1.5 py-px text-[10px] text-amber-300">Check audio</span>
            )}
            {edited && (
              <span className="rounded bg-amber-400/10 px-1.5 py-px text-[10px] font-medium text-amber-300">
                Edited
              </span>
            )}
          </span>
          <span
            lang={lang}
            dir="auto"
            className={`mt-1 block text-sm leading-relaxed break-words ${
              empty ? 'text-zinc-600 italic' : isActive || isSelected ? 'text-white' : 'text-zinc-300'
            }`}
          >
            {empty ? 'Empty caption' : caption.text}
          </span>
        </span>
      </button>
    </li>
  );
});

/**
 * Scrollable caption list. Follows the active caption during playback unless
 * the user has just scrolled the list themselves.
 */
export default function CaptionList({ captions, activeId, activeIds, selectedId, lang, onSelect, videoRef }) {
  const listRef = useRef(null);
  const lastUserScrollRef = useRef(0);

  const scrollToCaption = (id, behavior = 'smooth') => {
    const container = listRef.current;
    const item = container?.querySelector(`[data-caption-id="${id}"]`);
    if (!container || !item) return;
    // The list is `relative`, so offsetTop is measured from its top edge.
    const top = item.offsetTop;
    const bottom = top + item.offsetHeight;
    const visible = top >= container.scrollTop && bottom <= container.scrollTop + container.clientHeight;
    if (!visible) {
      container.scrollTo({ top: Math.max(0, top - container.clientHeight / 3), behavior });
    }
  };

  useEffect(() => {
    if (!activeId) return;
    const playing = videoRef.current && !videoRef.current.paused;
    const userScrolledRecently = Date.now() - lastUserScrollRef.current < USER_SCROLL_PAUSE_MS;
    if (playing && !userScrolledRecently) scrollToCaption(activeId);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeId]);

  // Keep a newly selected caption (e.g. after add or split) in view.
  useEffect(() => {
    if (selectedId) scrollToCaption(selectedId);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedId]);

  const markUserScroll = () => {
    lastUserScrollRef.current = Date.now();
  };

  return (
    <ol
      ref={listRef}
      onWheel={markUserScroll}
      onTouchMove={markUserScroll}
      onKeyDown={markUserScroll}
      className="relative min-h-0 flex-1 space-y-1 overflow-y-auto overscroll-contain px-2 py-2 [scrollbar-color:rgba(255,255,255,0.12)_transparent] [scrollbar-width:thin]"
      aria-label="Captions"
    >
      {captions.map((caption, index) => (
        <CaptionRow
          key={caption.id}
          caption={caption}
          index={index}
          isActive={caption.id === activeId || Boolean(activeIds?.includes(caption.id))}
          isSelected={caption.id === selectedId}
          lang={lang}
          onSelect={onSelect}
        />
      ))}
    </ol>
  );
}
