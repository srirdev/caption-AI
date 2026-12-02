import { memo, useMemo, useState } from 'react';
import { Check, Clock, Loader2, Pencil, Plus, RefreshCw, Trash2, X } from 'lucide-react';
import StyledCaption from '../captions/StyledCaption';
import { textTypeLabel } from '../../data/creativeOptions';
import { formatTimestamp } from '../../utils/captionUtils';
import { mergeStyle } from '../../utils/captionStyleUtils';
import { suggestionStyle } from '../../utils/creativeUtils';
import { DEFAULT_CAPTION_STYLE } from '../../data/captionTemplates';

const PREVIEW_SCALE = 2.2;

/** One AI idea: preview, text and actions. */
const SuggestionCard = memo(function SuggestionCard({
  suggestion,
  regenerating,
  busy,
  onAdd,
  onSave,
  onRegenerate,
  onDelete,
  onSeek,
}) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(suggestion.text);

  const previewStyle = useMemo(() => {
    const style = mergeStyle(DEFAULT_CAPTION_STYLE, suggestionStyle(suggestion));
    return mergeStyle(style, {
      fontSize: Math.min(style.fontSize * PREVIEW_SCALE, 17),
      position: { x: 0.5, y: 0.5 },
      maxWidth: 0.92,
    });
  }, [suggestion]);
  const previewCaption = useMemo(
    () => ({ id: suggestion.id, start: 0, end: 1, text: suggestion.text, words: [] }),
    [suggestion.id, suggestion.text],
  );

  const save = () => {
    const text = draft.trim();
    if (text) onSave(suggestion.id, text);
    setEditing(false);
  };

  return (
    <li
      className={`overflow-hidden rounded-xl border transition-colors border-white/[0.08] bg-white/[0.02] ${regenerating ? 'opacity-60' : ''}`}
      data-suggestion-id={suggestion.id}
    >
      <div className="relative">
        <div className="cc-stage relative flex aspect-[16/7] items-center justify-center overflow-hidden bg-[radial-gradient(ellipse_at_30%_20%,#3b3350,transparent_60%),linear-gradient(160deg,#1d1b26,#0d0d12)] px-2">
          <div className="pointer-events-none" style={{ maxWidth: '94%', textAlign: previewStyle.align }}>
            <StyledCaption caption={previewCaption} style={previewStyle} source={null} lang={suggestion.language} />
          </div>
        </div>
        <span className="absolute top-1.5 right-1.5 rounded-md bg-black/55 px-1.5 py-0.5 text-[10px] font-semibold tracking-wide text-white uppercase backdrop-blur">
          {textTypeLabel(suggestion.category)}
        </span>
        {suggestion.addedCount > 0 && (
          <span className="absolute bottom-1.5 left-1.5 flex items-center gap-1 rounded-md bg-emerald-500/80 px-1.5 py-0.5 text-[10px] font-semibold text-white">
            <Check className="size-3" />
            On video
          </span>
        )}
      </div>

      <div className="space-y-2 p-2.5">
        {editing ? (
          <div>
            <textarea
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              rows={2}
              autoFocus
              dir="auto"
              lang={suggestion.language}
              aria-label="Edit suggestion text"
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey) {
                  e.preventDefault();
                  save();
                }
                if (e.key === 'Escape') setEditing(false);
              }}
              className="w-full resize-none rounded-lg border border-white/10 bg-ink-800 px-2.5 py-2 text-sm text-zinc-100 outline-none focus:border-accent-400/60"
            />
            <div className="mt-1.5 flex justify-end gap-1.5">
              <button type="button" onClick={() => { setDraft(suggestion.text); setEditing(false); }} className="btn-secondary px-2 py-1 text-[11px]">
                <X className="size-3" /> Cancel
              </button>
              <button type="button" onClick={save} className="btn-primary px-2 py-1 text-[11px]">
                <Check className="size-3" /> Save
              </button>
            </div>
          </div>
        ) : (
          <p className="text-sm leading-snug font-medium text-zinc-100" dir="auto" lang={suggestion.language}>
            {suggestion.text}
          </p>
        )}

        <button
          type="button"
          onClick={() => onSeek(suggestion.start)}
          className="flex w-full cursor-pointer items-center gap-1.5 text-left text-[11px] text-zinc-400 hover:text-zinc-200"
          title="Jump to this moment"
        >
          <Clock className="size-3 shrink-0" />
          <span className="font-mono tabular-nums">
            {formatTimestamp(suggestion.start)}–{formatTimestamp(suggestion.end)}
          </span>
                  </button>

        <div className="flex items-center gap-1 pt-0.5">
          <button
            type="button"
            onClick={() => onAdd(suggestion)}
            disabled={editing || regenerating}
            className="btn-primary flex-1 px-2 py-1.5 text-[11px]"
          >
            <Plus className="size-3.5" />
            {suggestion.addedCount > 0 ? 'Add again' : 'Add to video'}
          </button>
          <button
            type="button"
            onClick={() => setEditing(true)}
            disabled={editing || regenerating}
            className="icon-btn size-7"
            aria-label="Edit text"
            title="Edit text"
          >
            <Pencil className="size-3.5" />
          </button>
          <button
            type="button"
            onClick={() => onRegenerate(suggestion)}
            disabled={busy || editing}
            className="icon-btn size-7 disabled:cursor-not-allowed disabled:opacity-40"
            aria-label="Regenerate"
            title="Regenerate this suggestion"
          >
            {regenerating ? <Loader2 className="size-3.5 animate-spin" /> : <RefreshCw className="size-3.5" />}
          </button>
          <button
            type="button"
            onClick={() => onDelete(suggestion.id)}
            className="icon-btn size-7 hover:text-red-300"
            aria-label="Reject suggestion"
            title="Reject"
          >
            <Trash2 className="size-3.5" />
          </button>
        </div>
      </div>
    </li>
  );
});

export default SuggestionCard;
