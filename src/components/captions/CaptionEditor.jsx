import { useEffect, useRef, useState } from 'react';
import { Combine, Copy, MousePointerClick, Play, RotateCcw, Scissors, Trash2, TriangleAlert } from 'lucide-react';
import TimeField from './TimeField';
import { loadAccuracy, saveAccuracy } from './AccuracySettings';
import { reviewWords, spellingEdit, withSpelling } from '../../utils/captionReview';
import { canReset, findOverlaps, formatTimestamp, validateTiming } from '../../utils/captionUtils';
import { textTypeLabel } from '../../data/creativeOptions';

/** Two-step delete: the first click asks, the second deletes. */
function DeleteButton({ label, onDelete }) {
  const [confirming, setConfirming] = useState(false);
  if (!confirming) {
    return (
      <button type="button" onClick={() => setConfirming(true)} className="btn-danger w-full">
        <Trash2 className="size-4" />
        {label}
      </button>
    );
  }
  return (
    <div className="flex items-center gap-2 rounded-xl border border-red-500/25 bg-red-500/[0.06] p-2" role="group" aria-label="Confirm delete">
      <span className="flex-1 pl-1 text-xs text-red-200">Delete this?</span>
      <button type="button" onClick={() => setConfirming(false)} className="btn-secondary px-3 py-1.5 text-xs">
        Keep
      </button>
      <button type="button" onClick={onDelete} className="btn px-3 py-1.5 text-xs bg-red-500/80 text-white hover:bg-red-500" autoFocus>
        Delete
      </button>
    </div>
  );
}

/** Edits the selected caption – or, in overlay mode, a text overlay. `children` adds extra sections (word styling). */
export default function CaptionEditor({ caption, index, total, captions, duration, lang, videoRef, actions, children }) {
  const textareaRef = useRef(null);
  const [timingError, setTimingError] = useState(null);
  const [actionError, setActionError] = useState(null);
  const [spellingMessage, setSpellingMessage] = useState('');

  // Clear messages when switching captions.
  useEffect(() => {
    setTimingError(null);
    setActionError(null);
  }, [caption?.id]);

  useEffect(() => setSpellingMessage(''), [caption?.id, caption?.text]);

  // Focus the text box for brand-new, empty captions.
  useEffect(() => {
    if (caption && caption.source === 'manual' && !caption.text) textareaRef.current?.focus();
  }, [caption?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!caption) {
    return (
      <div className="flex h-full flex-col items-center justify-center p-8 text-center">
        <MousePointerClick className="size-6 text-zinc-500" />
        <p className="mt-3 text-sm font-medium text-zinc-300">Nothing selected</p>
        <p className="mt-1 max-w-[15rem] text-xs text-zinc-500">Pick a caption or text from the list or timeline.</p>
      </div>
    );
  }

  const commitTiming = (start, end) => {
    const error = validateTiming(start, end, duration);
    setTimingError(error);
    if (!error) actions.updateTiming(caption.id, start, end);
    return error;
  };

  const playhead = () => Math.round((videoRef.current?.currentTime ?? 0) * 1000) / 1000;

  const playCaption = () => {
    const video = videoRef.current;
    if (!video) return;
    video.currentTime = caption.start;
    video.play().catch(() => {});
  };

  const isOverlay = caption.kind === 'overlay';
  // Overlays are meant to overlap captions and each other, so no warning for them.
  const overlaps = isOverlay ? [] : findOverlaps(captions, caption);
  const isLast = index === total - 1;
  const spelling = !isOverlay && spellingEdit(caption);
  const uncertain = isOverlay ? [] : reviewWords(caption);

  const remember = () => {
    try {
      const options = loadAccuracy();
      saveAccuracy({ ...options, spellings: withSpelling(options.spellings, spelling) });
      setSpellingMessage('Saved for future Thanglish captions on this device. Manage in Settings.');
    } catch (error) {
      setSpellingMessage(error.message);
    }
  };

  return (
    <div className="flex flex-col p-4">
      <p className="text-xs font-medium text-zinc-500">
        {isOverlay ? `Text ${index + 1} of ${total} · ${textTypeLabel(caption.category)}` : `Caption ${index + 1} of ${total}`}
      </p>

      <label htmlFor="caption-text" className="sr-only">
        {isOverlay ? 'Text' : 'Caption text'}
      </label>
      <textarea
        id="caption-text"
        ref={textareaRef}
        lang={lang}
        dir="auto"
        rows={3}
        value={caption.text}
        placeholder="Type here…"
        onChange={(event) => actions.updateText(caption.id, event.target.value)}
        className="mt-2 w-full resize-none rounded-xl border border-white/10 bg-ink-800 px-3.5 py-3 text-[15px] leading-relaxed text-zinc-100 transition-colors outline-none placeholder:text-zinc-600 focus:border-accent-400/60"
      />

      {!isOverlay && caption.inspectionFlag && caption.text === caption.original?.text && (
        <p className="mt-2 text-xs text-amber-300">Qwen3 flagged this line. Replay it to check the wording.</p>
      )}
      {uncertain.length > 0 && (
        <p className="mt-2 text-xs text-amber-300">Check these words against the audio · {uncertain.map((w) => w.text).join(' · ')}</p>
      )}
      {spelling && !spellingMessage && (
        <button className="btn-secondary mt-2 break-words" type="button" onClick={remember}>
          Remember {spelling.source} → {spelling.replacement} for future videos
        </button>
      )}
      {spellingMessage && <p role="status" className="mt-2 text-xs text-zinc-300">{spellingMessage}</p>}
      <div className="mt-3 grid grid-cols-2 gap-3">
        <TimeField
          key={`${caption.id}-start`}
          label="Start"
          value={caption.start}
          invalid={Boolean(timingError)}
          onCommit={(start) => commitTiming(start, caption.end)}
          onUsePlayhead={() => commitTiming(playhead(), caption.end)}
        />
        <TimeField
          key={`${caption.id}-end`}
          label="End"
          value={caption.end}
          invalid={Boolean(timingError)}
          onCommit={(end) => commitTiming(caption.start, end)}
          onUsePlayhead={() => commitTiming(caption.start, playhead())}
        />
      </div>

      {timingError && (
        <p role="alert" className="mt-2 text-xs text-red-300">
          {timingError}
        </p>
      )}
      {!timingError && overlaps.length > 0 && (
        <p className="mt-2 flex items-start gap-1.5 text-xs text-amber-300/90">
          <TriangleAlert className="mt-px size-3.5 shrink-0" />
          Overlaps {overlaps.length === 1 ? 'another caption' : `${overlaps.length} captions`} at{' '}
          {overlaps.map((o) => formatTimestamp(o.start)).join(', ')}
        </p>
      )}

      <div className="mt-4 grid grid-cols-2 gap-2">
        <button type="button" onClick={playCaption} className="btn-secondary px-3">
          <Play className="size-4" />
          Play
        </button>
        {isOverlay ? (
          <button type="button" onClick={() => actions.duplicateOverlay(caption.id)} className="btn-secondary px-3">
            <Copy className="size-4" />
            Duplicate
          </button>
        ) : (
          <>
            <button
              type="button"
              onClick={() => setActionError(actions.split(caption.id, textareaRef.current?.selectionStart))}
              className="btn-secondary px-3"
              title="Split at the text cursor"
            >
              <Scissors className="size-4" />
              Split
            </button>
            <button
              type="button"
              onClick={() => setActionError(actions.mergeWithNext(caption.id))}
              disabled={isLast}
              className="btn-secondary px-3"
              title="Join with the next caption"
            >
              <Combine className="size-4" />
              Merge
            </button>
            <button
              type="button"
              onClick={() => {
                actions.resetCaption(caption.id);
                setTimingError(null);
              }}
              disabled={!canReset(caption)}
              className="btn-secondary px-3"
              title="Undo your changes to this caption"
            >
              <RotateCcw className="size-4" />
              Undo edits
            </button>
          </>
        )}
      </div>

      {actionError && (
        <p role="alert" className="mt-2 text-xs text-red-300">
          {actionError}
        </p>
      )}

      {children}

      <div className="mt-5">
        <DeleteButton key={caption.id} label={isOverlay ? 'Delete text' : 'Delete caption'} onDelete={() => actions.remove(caption.id)} />
      </div>
    </div>
  );
}
