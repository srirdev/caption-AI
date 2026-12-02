import { Bold, Italic, MousePointerClick, RotateCcw, Sparkles, Underline } from 'lucide-react';
import { ColorField, FontSelect, Section, Slider, Switch, ToggleButton } from './controls';
import { buildWordModels, hasWordTimings } from '../../utils/captionStyleUtils';
import { formatTimestamp } from '../../utils/captionUtils';

/** Flips a boolean override; drops it (undefined = inherit) when it matches the caption. */
function nextTri(override, inherited) {
  const next = !(override ?? inherited);
  return next === inherited ? undefined : next;
}

/** Words tab: pick a word of the selected caption and override its style. */
export default function WordStyler({ caption, style, selectedIndex, onSelectWord, onUpdateWord, onResetAll, lang }) {
  if (!caption) {
    return (
      <div className="flex flex-col items-center px-6 py-12 text-center">
        <MousePointerClick className="size-5 text-zinc-500" />
        <p className="mt-3 text-sm font-medium text-zinc-300">No caption selected</p>
        <p className="mt-1 text-xs leading-relaxed text-zinc-500">
          Select a caption in the list below, or click a word on the video.
        </p>
      </div>
    );
  }

  const words = buildWordModels(caption, style).flat();
  const timed = hasWordTimings(caption);
  const word = selectedIndex !== null ? words.find((w) => w.index === selectedIndex) : null;
  const override = word?.override ?? {};
  const styledCount = Object.keys(caption.styling?.words ?? {}).length;
  const update = (patch) => onUpdateWord(word.index, patch);
  const inheritedBold = style.fontWeight >= 700;

  return (
    <>
      <Section
        title="Words in this caption"
        action={
          styledCount > 0 && (
            <button type="button" onClick={onResetAll} className="inline-flex cursor-pointer items-center gap-1 text-[11px] text-zinc-500 hover:text-zinc-200">
              <RotateCcw className="size-3" />
              Reset all ({styledCount})
            </button>
          )
        }
      >
        {words.length === 0 ? (
          <p className="text-xs text-zinc-500">This caption is empty. Type some text first.</p>
        ) : (
          <div className="flex flex-wrap gap-1" lang={lang} dir="auto" role="listbox" aria-label="Words">
            {words.map((w) => {
              const selected = w.index === selectedIndex;
              return (
                <button
                  key={w.index}
                  type="button"
                  role="option"
                  aria-selected={selected}
                  onClick={() => onSelectWord(selected ? null : w.index)}
                  className={`relative cursor-pointer rounded-md border px-2 py-1 text-xs transition-colors ${
                    selected
                      ? 'border-accent-400/70 bg-accent-500/20 text-white'
                      : 'border-white/[0.08] bg-white/[0.03] text-zinc-300 hover:border-white/20'
                  }`}
                  style={w.override?.color ? { color: w.override.color } : undefined}
                >
                  {w.text}
                  {(w.override || w.isKeyword) && (
                    <span
                      className={`absolute -top-1 -right-1 size-2 rounded-full ring-2 ring-ink-850 ${w.override ? 'bg-accent-400' : 'bg-amber-400'}`}
                      title={w.override ? 'Custom style' : 'Keyword'}
                    />
                  )}
                </button>
              );
            })}
          </div>
        )}
        <p className="text-[11px] leading-snug text-zinc-500">
          {timed
            ? 'Word timings from the transcription are kept for each word.'
            : 'This caption has segment-level timing only (no per-word timings).'}{' '}
          <span className="text-zinc-600">● keyword · ● custom</span>
        </p>
      </Section>

      {word ? (
        <>
          <Section
            title={`“${word.text}”`}
            action={
              <button
                type="button"
                onClick={() => onUpdateWord(word.index, null)}
                disabled={!word.override}
                className="inline-flex cursor-pointer items-center gap-1 text-[11px] text-zinc-500 hover:text-zinc-200 disabled:cursor-default disabled:opacity-40"
              >
                <RotateCcw className="size-3" />
                Reset word
              </button>
            }
          >
            <p className="font-mono text-[11px] text-zinc-500">
              {word.start !== null ? `${formatTimestamp(word.start)} → ${formatTimestamp(word.end)}` : 'No word-level timestamp'}
            </p>
            <Switch
              label="Highlight as keyword"
              description="Uses the caption's highlight color and font."
              checked={word.isKeyword}
              onChange={(on) => update({ emphasis: on })}
            />
            <ColorField label="Color" value={override.color} onChange={(color) => update({ color })} onClear={() => update({ color: undefined })} />
            <FontSelect label="Font" value={override.fontFamily ?? null} inheritLabel="Caption font" onChange={(fontFamily) => update({ fontFamily: fontFamily ?? undefined })} />
            <Slider
              label="Size"
              min={0.5}
              max={2}
              step={0.05}
              value={override.fontScale ?? 1}
              onChange={(fontScale) => update({ fontScale: fontScale === 1 ? undefined : fontScale })}
              format={(v) => `${Math.round(v * 100)}%`}
            />
            <div className="flex gap-1.5">
              <ToggleButton
                label="Bold"
                icon={Bold}
                pressed={override.bold ?? inheritedBold}
                onClick={() => update({ bold: nextTri(override.bold, inheritedBold) })}
              />
              <ToggleButton
                label="Italic"
                icon={Italic}
                pressed={override.italic ?? style.italic}
                onClick={() => update({ italic: nextTri(override.italic, style.italic) })}
              />
              <ToggleButton
                label="Underline"
                icon={Underline}
                pressed={override.underline ?? style.underline}
                onClick={() => update({ underline: nextTri(override.underline, style.underline) })}
              />
            </div>
          </Section>

          <Section title="Word effects">
            <ColorField
              label="Background highlight"
              value={override.background}
              onChange={(background) => update({ background })}
              onClear={() => update({ background: undefined })}
              clearLabel="None"
            />
            <ColorField
              label="Outline color"
              value={override.outlineColor}
              onChange={(outlineColor) => update({ outlineColor, outlineWidth: override.outlineWidth ?? Math.max(style.outlineWidth, 0.05) })}
              onClear={() => update({ outlineColor: undefined, outlineWidth: undefined })}
            />
            <Slider
              label="Outline thickness"
              min={0}
              max={0.15}
              step={0.005}
              value={override.outlineWidth ?? style.outlineWidth}
              onChange={(outlineWidth) => update({ outlineWidth })}
              format={(v) => `${(v * 100).toFixed(1)}`}
            />
            <Slider
              label="Shadow"
              min={0}
              max={1}
              step={0.05}
              value={override.shadow ?? style.shadow}
              onChange={(shadow) => update({ shadow })}
              format={(v) => `${Math.round(v * 100)}%`}
            />
          </Section>
        </>
      ) : (
        words.length > 0 && (
          <p className="flex items-center gap-2 px-4 py-4 text-xs text-zinc-500">
            <Sparkles className="size-4 shrink-0 text-accent-300" />
            Select a word above or click it on the video to style it individually.
          </p>
        )
      )}
    </>
  );
}
