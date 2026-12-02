import { OVERLAY_POSITIONS } from '../data/creativeOptions';
import { templateStyle } from '../data/captionTemplates';

// Hooks and titles read as headlines, so they are drawn a little larger.
const HEADLINE_SCALE = { opening_hook: 1.25, main_title: 1.25, closing: 1.1, call_to_action: 1.05 };

/**
 * Style for a suggestion: its recommended Phase 3 template, applied as a full
 * per-item override so overlays don't change when the caption style changes.
 */
export function suggestionStyle(suggestion) {
  // eslint-disable-next-line no-unused-vars
  const { templateId, modified, position, ...style } = templateStyle(suggestion.template);
  return {
    ...style,
    fontSize: Math.round(style.fontSize * (HEADLINE_SCALE[suggestion.category] ?? 1) * 10) / 10,
    activeWord: false, // Overlays have no word timings.
    animation: style.animation.type === 'karaoke' ? { ...style.animation, type: 'pop' } : style.animation,
  };
}

/** Converts a suggestion into an overlay for CaptionContext.addOverlays. */
export function suggestionToOverlay(suggestion) {
  const style = suggestionStyle(suggestion);
  return {
    text: suggestion.text,
    start: suggestion.start,
    end: suggestion.end,
    category: suggestion.category,
    suggestionId: suggestion.id,
    source: 'ai',
    defaultStyle: style, // restored by "Reset" in the style panel
    styling: {
      style,
      position: OVERLAY_POSITIONS[suggestion.category] ?? { x: 0.5, y: 0.3 },
    },
  };
}

/** Caption lines in the shape the backend expects as transcript context. */
export function transcriptFromCaptions(captions) {
  return captions
    .filter((c) => c.text.trim())
    .map((c) => ({ id: c.id, start: c.start, end: c.end, text: c.text.trim() }));
}

/**
 * A manually added text overlay at `time` (no AI involved). Uses the same
 * shape and styling path as AI suggestions so it can be edited, restyled,
 * duplicated and exported like any other overlay.
 */
export function manualOverlay(time, duration) {
  const limit = Number.isFinite(duration) && duration > 0 ? duration : Infinity;
  const start = Math.max(0, Math.min(time, limit - 0.5));
  const end = Math.min(start + 3, limit);
  const overlay = suggestionToOverlay({
    id: null,
    text: 'Your text here',
    start: Math.round(start * 100) / 100,
    end: Math.round(end * 100) / 100,
    category: 'main_title',
    template: 'boldCreator',
  });
  return { ...overlay, source: 'manual', suggestionId: null };
}
