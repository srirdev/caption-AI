import { useEffect, useState } from 'react';
import { Crosshair, Minus, Plus } from 'lucide-react';
import { formatTimestamp, parseTimestamp } from '../../utils/captionUtils';

const NUDGE = 0.1;

/**
 * Editable timestamp ("m:ss.cc" or plain seconds). Commits on blur or Enter;
 * `onCommit(seconds)` returns an error message to keep the draft open.
 */
export default function TimeField({ label, value, onCommit, onUsePlayhead, invalid }) {
  const [draft, setDraft] = useState(formatTimestamp(value));
  const [focused, setFocused] = useState(false);

  useEffect(() => {
    if (!focused) setDraft(formatTimestamp(value));
  }, [value, focused]);

  const commit = (seconds) => {
    const error = onCommit(seconds);
    if (!error) setDraft(formatTimestamp(seconds));
    return error;
  };

  const commitDraft = () => {
    const seconds = parseTimestamp(draft);
    if (Number.isNaN(seconds)) {
      onCommit(NaN);
      return;
    }
    commit(seconds);
  };

  const nudge = (delta) => commit(Math.round((value + delta) * 1000) / 1000);

  const id = `time-${label.toLowerCase().replace(/\s+/g, '-')}`;

  return (
    <div>
      <label htmlFor={id} className="mb-1.5 block text-[11px] font-medium tracking-wide text-zinc-500 uppercase">
        {label}
      </label>
      <div
        className={`flex items-center rounded-xl border bg-ink-800 transition-colors focus-within:border-accent-400/60 ${
          invalid ? 'border-red-500/50' : 'border-white/10'
        }`}
      >
        <button
          type="button"
          onClick={() => nudge(-NUDGE)}
          className="flex size-9 shrink-0 cursor-pointer items-center justify-center text-zinc-500 transition-colors hover:text-zinc-100"
          aria-label={`${label} minus 0.1 seconds`}
        >
          <Minus className="size-3.5" />
        </button>
        <input
          id={id}
          value={draft}
          inputMode="decimal"
          spellCheck={false}
          onFocus={() => setFocused(true)}
          onBlur={() => {
            setFocused(false);
            commitDraft();
          }}
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === 'Enter') {
              event.preventDefault();
              commitDraft();
            } else if (event.key === 'Escape') {
              setDraft(formatTimestamp(value));
              event.currentTarget.blur();
            } else if (event.key === 'ArrowUp' || event.key === 'ArrowDown') {
              event.preventDefault();
              nudge(event.key === 'ArrowUp' ? NUDGE : -NUDGE);
            }
          }}
          aria-invalid={invalid || undefined}
          className="w-full min-w-0 bg-transparent py-2 text-center font-mono text-sm text-zinc-100 tabular-nums outline-none"
        />
        <button
          type="button"
          onClick={() => nudge(NUDGE)}
          className="flex size-9 shrink-0 cursor-pointer items-center justify-center text-zinc-500 transition-colors hover:text-zinc-100"
          aria-label={`${label} plus 0.1 seconds`}
        >
          <Plus className="size-3.5" />
        </button>
      </div>
      <button
        type="button"
        onClick={onUsePlayhead}
        className="mt-1.5 inline-flex cursor-pointer items-center gap-1 text-[11px] text-zinc-500 transition-colors hover:text-accent-300"
      >
        <Crosshair className="size-3" />
        Set to playhead
      </button>
    </div>
  );
}
