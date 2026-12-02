import { AlignCenter, AlignLeft, AlignRight, Bold, CaseUpper, Italic, RotateCcw, Underline } from 'lucide-react';
import { AnimationGallery } from './StyleLibrary';
import { Advanced, ColorField, FontSelect, Section, Segmented, Slider, Switch, ToggleButton } from './controls';
import { ANIMATIONS, POSITION_PRESETS, templateStyle } from '../../data/captionTemplates';
import { OVERLAY_POSITIONS } from '../../data/creativeOptions';
import { hasWordTimings, resolveCaptionStyle } from '../../utils/captionStyleUtils';

export const PANEL_TABS = [
  { id: 'edit', label: 'Edit' },
  { id: 'style', label: 'Style' },
  { id: 'position', label: 'Position' },
  { id: 'animation', label: 'Animation' },
];

const ALIGN_OPTIONS = [
  { value: 'left', label: 'Align left', icon: AlignLeft },
  { value: 'center', label: 'Align center', icon: AlignCenter },
  { value: 'right', label: 'Align right', icon: AlignRight },
];

const pct = (v) => `${Math.round(v * 100)}%`;

function ResetButton({ onClick, label = 'Reset', disabled }) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      className="inline-flex cursor-pointer items-center gap-1 text-[11px] text-zinc-500 transition-colors hover:text-zinc-200 disabled:cursor-default disabled:opacity-40 disabled:hover:text-zinc-500"
    >
      <RotateCcw className="size-3" />
      {label}
    </button>
  );
}

/** "All captions / This caption" – only shown when a speech caption is selected. */
function ScopeSwitch({ scope, onChange, caption }) {
  if (!caption) return null;
  if (caption.kind === 'overlay') {
    return <p className="border-b border-white/[0.06] px-4 py-3 text-xs text-sky-200/90">Styling this text only</p>;
  }
  return (
    <div className="border-b border-white/[0.06] px-4 py-3">
      <Segmented
        label="Apply changes to"
        size="sm"
        value={scope}
        onChange={onChange}
        options={[
          { value: 'all', label: 'All captions' },
          { value: 'caption', label: 'This caption' },
        ]}
      />
    </div>
  );
}

function StyleTab({ style, update, onReset, canReset, captionWordTimings }) {
  const bold = style.fontWeight >= 700;
  return (
    <>
      <Section title="Text" action={<ResetButton onClick={onReset} disabled={!canReset} />}>
        <FontSelect label="Font" value={style.fontFamily} onChange={(v) => update({ fontFamily: v ?? 'Poppins' })} />
        <Slider label="Size" min={2} max={14} step={0.1} value={style.fontSize} onChange={(v) => update({ fontSize: v })} format={(v) => v.toFixed(1)} />
        <div className="flex gap-1.5">
          <ToggleButton label="Bold" icon={Bold} pressed={bold} onClick={() => update({ fontWeight: bold ? 400 : 800 })} />
          <ToggleButton label="Italic" icon={Italic} pressed={style.italic} onClick={() => update({ italic: !style.italic })} />
          <ToggleButton label="Underline" icon={Underline} pressed={style.underline} onClick={() => update({ underline: !style.underline })} />
          <ToggleButton label="Uppercase" icon={CaseUpper} pressed={style.uppercase} onClick={() => update({ uppercase: !style.uppercase })} />
        </div>
        <ColorField label="Color" value={style.textColor} onChange={(textColor) => update({ textColor })} />
        <ColorField label="Highlight color" value={style.highlightColor} onChange={(highlightColor) => update({ highlightColor })} />
      </Section>

      <Advanced label="Highlighting">
        <Switch
          label="Highlight words as they're spoken"
          description={captionWordTimings === false ? 'This caption has no word timing.' : undefined}
          checked={style.activeWord}
          onChange={(activeWord) => update({ activeWord })}
        />
        {style.activeWord && (
          <Slider label="Spoken word size" min={1} max={1.4} step={0.01} value={style.activeScale} onChange={(activeScale) => update({ activeScale })} format={pct} />
        )}
        <div>
          <p className="mb-1.5 text-xs text-zinc-400">Highlight words</p>
          <Segmented
            label="Highlight words"
            size="sm"
            value={style.keywords}
            onChange={(keywords) => update({ keywords })}
            options={[
              { value: 'auto', label: 'Automatic', title: 'Highlights the key word in each caption' },
              { value: 'manual', label: 'Only ones I pick', title: 'Pick words under Edit › Words' },
            ]}
          />
        </div>
        <div>
          <p className="mb-1.5 text-xs text-zinc-400">Highlight look</p>
          <Segmented
            label="Highlight look"
            size="sm"
            value={style.highlightStyle}
            onChange={(highlightStyle) => update({ highlightStyle })}
            options={[
              { value: 'text', label: 'Colored text' },
              { value: 'background', label: 'Colored box' },
            ]}
          />
        </div>
        {style.highlightStyle === 'background' && (
          <ColorField label="Highlighted text color" value={style.highlightTextColor} onChange={(highlightTextColor) => update({ highlightTextColor })} />
        )}
        <FontSelect label="Highlight font" value={style.highlightFontFamily} inheritLabel="Same as text" onChange={(highlightFontFamily) => update({ highlightFontFamily })} />
      </Advanced>

      <Advanced label="Outline, shadow and background">
        <ColorField label="Outline color" value={style.outlineColor} onChange={(outlineColor) => update({ outlineColor })} />
        <Slider label="Outline" min={0} max={0.15} step={0.005} value={style.outlineWidth} onChange={(outlineWidth) => update({ outlineWidth })} format={(v) => `${(v * 100).toFixed(1)}`} />
        <Slider label="Shadow" min={0} max={1} step={0.05} value={style.shadow} onChange={(shadow) => update({ shadow })} format={pct} />
        <ColorField label="Background color" value={style.boxColor} onChange={(boxColor) => update({ boxColor, boxOpacity: style.boxOpacity || 0.6 })} />
        <Slider label="Background opacity" min={0} max={1} step={0.05} value={style.boxOpacity} onChange={(boxOpacity) => update({ boxOpacity })} format={pct} />
      </Advanced>

      <Advanced label="Alignment and spacing">
        <Segmented label="Text alignment" options={ALIGN_OPTIONS} value={style.align} onChange={(align) => update({ align })} />
        <Slider label="Letter spacing" min={-0.05} max={0.3} step={0.005} value={style.letterSpacing} onChange={(letterSpacing) => update({ letterSpacing })} format={(v) => `${v.toFixed(2)}em`} />
        <Slider label="Line spacing" min={0.8} max={2} step={0.05} value={style.lineHeight} onChange={(lineHeight) => update({ lineHeight })} format={(v) => v.toFixed(2)} />
      </Advanced>
    </>
  );
}

function PositionTab({ style, globalStyle, caption, onGlobalPosition, onCaptionPosition, updateGlobal, showGuides, onShowGuidesChange }) {
  const isOverlay = caption?.kind === 'overlay';
  const custom = isOverlay || Boolean(caption?.styling?.position);
  const position = custom ? caption.styling.position : globalStyle.position;
  const setPosition = (next) => (custom ? onCaptionPosition(caption.id, next) : onGlobalPosition(next));
  const templatePosition = templateStyle(globalStyle.templateId).position;

  return (
    <>
      <Section
        title={custom ? (isOverlay ? 'This text' : 'This caption') : 'All captions'}
        action={
          <ResetButton
            onClick={() =>
              isOverlay
                ? onCaptionPosition(caption.id, OVERLAY_POSITIONS[caption.category] ?? { x: 0.5, y: 0.3 })
                : custom
                  ? onCaptionPosition(caption.id, null)
                  : onGlobalPosition(templatePosition)
            }
            label={custom && !isOverlay ? 'Use same as others' : 'Reset'}
          />
        }
      >
        <div className="grid grid-cols-5 gap-1">
          {POSITION_PRESETS.map((preset) => {
            const selected = Math.abs(position.y - preset.y) < 0.005 && Math.abs(position.x - 0.5) < 0.005;
            return (
              <button
                key={preset.id}
                type="button"
                onClick={() => setPosition({ x: 0.5, y: preset.y })}
                aria-pressed={selected}
                className={`flex cursor-pointer flex-col items-center gap-1 rounded-lg border px-1 py-1.5 transition-colors ${
                  selected ? 'border-accent-400/60 bg-accent-500/15' : 'border-white/[0.08] hover:border-white/20'
                }`}
              >
                <span className="relative h-7 w-5 rounded-[3px] border border-white/25">
                  <span className="absolute inset-x-0.5 h-0.5 -translate-y-1/2 rounded-full bg-current" style={{ top: `${preset.y * 100}%` }} />
                </span>
                <span className="text-[10px] leading-tight text-zinc-400">{preset.label}</span>
              </button>
            );
          })}
        </div>
        <p className="text-xs text-zinc-500">Or drag the text on the video.</p>
      </Section>

      <Advanced>
        <Slider label="Left – right" min={0} max={1} step={0.005} value={position.x} onChange={(x) => setPosition({ ...position, x })} format={pct} />
        <Slider label="Top – bottom" min={0} max={1} step={0.005} value={position.y} onChange={(y) => setPosition({ ...position, y })} format={pct} />
        <Slider label="Max width" min={0.4} max={0.96} step={0.01} value={style.maxWidth} onChange={(maxWidth) => updateGlobal({ maxWidth })} format={pct} />
        {caption && !isOverlay && (
          <Switch
            label="Place this caption separately"
            checked={custom}
            onChange={(on) => onCaptionPosition(caption.id, on ? { ...globalStyle.position } : null)}
          />
        )}
        <Switch label="Show safe-area guides" description="Keeps text clear of app buttons and edges" checked={showGuides} onChange={onShowGuidesChange} />
      </Advanced>
    </>
  );
}

function AnimationTab({ style, update, captionWordTimings }) {
  const { animation } = style;
  const meta = ANIMATIONS.find((a) => a.id === animation.type);
  const setAnimation = (patch) => update({ animation: { ...animation, ...patch } });
  const wordBased = ['typewriter', 'wordReveal', 'karaoke'].includes(animation.type);

  return (
    <>
      <AnimationGallery style={style} onSelectAnimation={(type) => setAnimation({ type })} />
      {wordBased && captionWordTimings === false && (
        <p className="mx-4 mb-3 rounded-lg bg-amber-400/[0.08] px-2.5 py-2 text-xs text-amber-200/90">
          This caption has no word timing, so words appear evenly instead of with the speech.
        </p>
      )}
      <Advanced label="Timing">
        <Slider
          label="Duration"
          min={0.05}
          max={3}
          step={0.05}
          value={animation.duration}
          onChange={(duration) => setAnimation({ duration })}
          format={(v) => `${v.toFixed(2)}s`}
          disabled={animation.type === 'none' || animation.type === 'karaoke'}
        />
        <Slider
          label="Delay"
          min={0}
          max={2}
          step={0.05}
          value={animation.delay}
          onChange={(delay) => setAnimation({ delay })}
          format={(v) => `${v.toFixed(2)}s`}
          disabled={animation.type === 'karaoke' || animation.type === 'fadeOut'}
        />
        <Slider
          label="Strength"
          min={0.2}
          max={2}
          step={0.05}
          value={animation.intensity}
          onChange={(intensity) => setAnimation({ intensity })}
          format={pct}
          disabled={!meta?.intensity}
        />
        <Switch
          label="Fade out at the end"
          checked={animation.fadeOut || animation.type === 'fadeOut'}
          disabled={animation.type === 'fadeOut'}
          onChange={(fadeOut) => setAnimation({ fadeOut })}
        />
      </Advanced>
    </>
  );
}

/**
 * RIGHT panel: settings for what is selected – edit (text and timing), style, position, animation.
 * Style and Animation apply to all captions or only the selected one.
 */
export default function StylePanel({
  tab,
  onTabChange,
  editContent,
  scope,
  onScopeChange,
  globalStyle,
  styleActions,
  caption,
  captionActions,
  showGuides,
  onShowGuidesChange,
}) {
  const isOverlay = caption?.kind === 'overlay';
  const effectiveScope = isOverlay ? 'caption' : caption ? scope : 'all';
  const captionScope = effectiveScope === 'caption';
  const style = captionScope ? resolveCaptionStyle(globalStyle, caption) : globalStyle;
  const update = captionScope ? (patch) => captionActions.updateCaptionStyle(caption.id, patch) : styleActions.updateStyle;
  const captionOverride = caption?.styling?.style;
  const onReset = isOverlay
    ? () => {
        // Back to the overlay's recommended style (not the global caption style).
        captionActions.updateCaptionStyle(caption.id, null);
        captionActions.updateCaptionStyle(caption.id, caption.defaultStyle ?? {});
      }
    : captionScope
      ? () => captionActions.updateCaptionStyle(caption.id, null)
      : styleActions.resetStyle;
  const canReset = isOverlay || (captionScope ? Boolean(captionOverride) : globalStyle.modified);
  const captionWordTimings = caption ? hasWordTimings(caption) : null;

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex gap-1 border-b border-white/[0.06] p-2" role="tablist" aria-label="Settings">
        {PANEL_TABS.map((t) => (
          <button
            key={t.id}
            type="button"
            role="tab"
            aria-selected={tab === t.id}
            onClick={() => onTabChange(t.id)}
            className={`flex-1 cursor-pointer rounded-lg px-2 py-2 text-xs font-medium transition-colors ${
              tab === t.id ? 'bg-white/[0.08] text-white' : 'text-zinc-400 hover:text-zinc-200'
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto [scrollbar-width:thin]" role="tabpanel">
        {tab === 'edit' && editContent}
        {(tab === 'style' || tab === 'animation') && (
          <ScopeSwitch scope={effectiveScope} onChange={(s) => onScopeChange(caption ? s : 'all')} caption={caption} />
        )}
        {tab === 'style' && (
          <StyleTab style={style} update={update} onReset={onReset} canReset={canReset} captionWordTimings={captionWordTimings} />
        )}
        {tab === 'position' && (
          <PositionTab
            style={isOverlay ? style : globalStyle}
            globalStyle={globalStyle}
            caption={caption}
            onGlobalPosition={(position) => styleActions.updateStyle({ position })}
            onCaptionPosition={captionActions.setCaptionPosition}
            updateGlobal={isOverlay ? update : styleActions.updateStyle}
            showGuides={showGuides}
            onShowGuidesChange={onShowGuidesChange}
          />
        )}
        {tab === 'animation' && <AnimationTab style={style} update={update} captionWordTimings={captionWordTimings} />}
      </div>
    </div>
  );
}
