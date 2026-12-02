import { memo, useMemo, useState } from 'react';
import { Check, Play } from 'lucide-react';
import StyledCaption from '../captions/StyledCaption';
import { ANIMATIONS, CAPTION_TEMPLATES, TEMPLATE_CATEGORIES, templateStyle } from '../../data/captionTemplates';
import { useLoopTimeSource } from '../../hooks/useCaptionAnimator';
import { mergeStyle } from '../../utils/captionStyleUtils';

// Sample caption for previews only (its word timings are demo data, never applied to real captions).
const SAMPLE_CAPTION = {
  id: 'sample',
  start: 0,
  end: 2.4,
  text: 'Welcome back to my channel!',
  words: [
    { text: 'Welcome', start: 0.1, end: 0.45 },
    { text: 'back', start: 0.45, end: 0.7 },
    { text: 'to', start: 0.7, end: 0.85 },
    { text: 'my', start: 0.85, end: 1.05 },
    { text: 'channel!', start: 1.05, end: 1.6 },
  ],
};
const LOOP_LENGTH = 3.2;
const REST_TIME = 1.9; // shows the last word highlighted for karaoke

// Preview cards are small, so captions are drawn larger relative to the card.
const PREVIEW_SCALE = 2.5;

const PreviewCard = memo(function PreviewCard({ style, label, selected, badge, onSelect, description }) {
  const [hovered, setHovered] = useState(false);
  const source = useLoopTimeSource(hovered, LOOP_LENGTH, REST_TIME);
  const previewStyle = useMemo(
    () =>
      mergeStyle(style, {
        fontSize: Math.min(style.fontSize * PREVIEW_SCALE, 19),
        position: { x: 0.5, y: 0.5 },
        maxWidth: 0.92,
      }),
    [style],
  );

  return (
    <button
      type="button"
      onClick={onSelect}
      onMouseEnter={() => setHovered(true)}
      onMouseLeave={() => setHovered(false)}
      onFocus={() => setHovered(true)}
      onBlur={() => setHovered(false)}
      aria-pressed={selected}
      title={description}
      className={`group relative w-full cursor-pointer overflow-hidden rounded-xl border text-left transition-all duration-200 ${
        selected
          ? 'border-accent-400/70 ring-1 ring-accent-400/50'
          : 'border-white/[0.07] hover:-translate-y-0.5 hover:border-white/20'
      }`}
    >
      <div className="cc-stage relative flex aspect-[16/10] items-center justify-center overflow-hidden bg-[radial-gradient(ellipse_at_30%_20%,#3b3350,transparent_60%),linear-gradient(160deg,#1d1b26,#0d0d12)] px-1.5">
        <div className="pointer-events-none" style={{ maxWidth: '92%', textAlign: previewStyle.align }}>
          <StyledCaption caption={SAMPLE_CAPTION} style={previewStyle} source={source} />
        </div>
        {!hovered && (
          <Play className="absolute right-1.5 bottom-1.5 size-3 fill-white/40 text-white/40 opacity-0 transition-opacity group-hover:opacity-100" />
        )}
      </div>
      <div className="flex items-center justify-between gap-1 bg-ink-900/80 px-2.5 py-1.5">
        <span className={`truncate text-[11px] font-medium ${selected ? 'text-white' : 'text-zinc-300'}`}>{label}</span>
        {badge}
        {selected && !badge && <Check className="size-3 shrink-0 text-accent-300" />}
      </div>
    </button>
  );
});

export function TemplateGallery({ style, onApplyTemplate }) {
  const [category, setCategory] = useState('all');
  const templates = useMemo(
    () => CAPTION_TEMPLATES.map((t) => ({ ...t, fullStyle: templateStyle(t.id) })),
    [],
  );
  const visible = category === 'all' ? templates : templates.filter((t) => t.category === category);

  return (
    <div className="p-3">
      <div className="mb-3 flex flex-wrap gap-1" role="tablist" aria-label="Template categories">
        {TEMPLATE_CATEGORIES.map((c) => (
          <button
            key={c.id}
            type="button"
            role="tab"
            aria-selected={category === c.id}
            onClick={() => setCategory(c.id)}
            className={`cursor-pointer rounded-lg px-2.5 py-1 text-[11px] font-medium transition-colors ${
              category === c.id ? 'bg-white/[0.1] text-white' : 'text-zinc-500 hover:text-zinc-200'
            }`}
          >
            {c.label}
          </button>
        ))}
      </div>
      <div className="grid grid-cols-2 gap-2">
        {visible.map((template) => {
          const selected = style.templateId === template.id;
          return (
            <PreviewCard
              key={template.id}
              style={template.fullStyle}
              label={template.name}
              selected={selected}
              description={`Apply the ${template.name} template`}
              badge={
                selected && style.modified ? (
                  <span className="shrink-0 rounded bg-amber-400/15 px-1 text-[9px] font-medium text-amber-300">Edited</span>
                ) : null
              }
              onSelect={() => onApplyTemplate(template.id)}
            />
          );
        })}
      </div>
    </div>
  );
}

export function AnimationGallery({ style, onSelectAnimation }) {
  return (
    <div className="grid grid-cols-2 gap-2 p-3">
      {ANIMATIONS.map((animation) => {
        const preview = mergeStyle(style, {
          animation: { ...style.animation, type: animation.id, duration: animation.id === 'typewriter' ? 1.2 : Math.max(style.animation.duration, 0.3), delay: 0 },
          activeWord: animation.id === 'karaoke' ? style.activeWord : false,
        });
        return (
          <PreviewCard
            key={animation.id}
            style={preview}
            label={animation.label}
            description={animation.description}
            selected={style.animation.type === animation.id}
            onSelect={() => onSelectAnimation(animation.id)}
          />
        );
      })}
    </div>
  );
}

