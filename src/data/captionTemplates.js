/**
 * Caption style presets.
 *
 * Global caption style shape (all sizes are relative so they survive any
 * video resolution or aspect ratio):
 * {
 *   templateId,
 *   fontFamily, fontSize,          // fontSize: % of the frame's shorter side
 *   fontWeight, italic, underline, uppercase,
 *   textColor,
 *   highlightColor,                // keywords + active word
 *   highlightTextColor,            // text colour on a 'background' highlight
 *   highlightStyle: 'text' | 'background',
 *   highlightFontFamily,           // null = same as fontFamily
 *   keywords: 'auto' | 'manual',    // auto = longest word per caption
 *   activeWord, activeScale,       // word-by-word highlight (needs word timings)
 *   outlineColor, outlineWidth,    // outlineWidth in em
 *   shadow,                        // 0–1
 *   boxColor, boxOpacity,          // background box behind the caption
 *   letterSpacing, lineHeight,     // letterSpacing in em
 *   align: 'left' | 'center' | 'right',
 *   position: { x, y },            // normalized 0–1 centre of the caption
 *   maxWidth,                      // normalized 0–1 of frame width
 *   animation: { type, duration, delay, intensity, fadeOut },
 * }
 */

export const DEFAULT_CAPTION_STYLE = {
  templateId: 'classic',
  fontFamily: 'Open Sans',
  fontSize: 5.2,
  fontWeight: 600,
  italic: false,
  underline: false,
  uppercase: false,
  textColor: '#FFFFFF',
  highlightColor: '#FFD60A',
  highlightTextColor: '#111111',
  highlightStyle: 'text',
  highlightFontFamily: null,
  keywords: 'manual',
  activeWord: false,
  activeScale: 1.08,
  outlineColor: '#000000',
  outlineWidth: 0,
  shadow: 0.75,
  boxColor: '#000000',
  boxOpacity: 0,
  letterSpacing: 0,
  lineHeight: 1.25,
  align: 'center',
  position: { x: 0.5, y: 0.84 },
  maxWidth: 0.86,
  animation: { type: 'fadeIn', duration: 0.25, delay: 0, intensity: 1, fadeOut: false },
};

export const POSITION_PRESETS = [
  { id: 'top', label: 'Top', y: 0.12 },
  { id: 'upper', label: 'Upper center', y: 0.3 },
  { id: 'center', label: 'Center', y: 0.5 },
  { id: 'lower', label: 'Lower center', y: 0.7 },
  { id: 'bottom', label: 'Bottom', y: 0.84 },
];

export const ANIMATIONS = [
  { id: 'none', label: 'None', description: 'Captions appear instantly' },
  { id: 'fadeIn', label: 'Fade In', description: 'Gently fades in', intensity: false },
  { id: 'fadeOut', label: 'Fade Out', description: 'Fades out before the caption ends', intensity: false },
  { id: 'pop', label: 'Pop', description: 'Springs in with a little overshoot', intensity: true },
  { id: 'bounce', label: 'Bounce', description: 'Drops in and bounces', intensity: true },
  { id: 'zoomIn', label: 'Zoom In', description: 'Grows smoothly into place', intensity: true },
  { id: 'slideUp', label: 'Slide Up', description: 'Rises from below', intensity: true },
  { id: 'slideDown', label: 'Slide Down', description: 'Drops from above', intensity: true },
  { id: 'typewriter', label: 'Typewriter', description: 'Letters type out progressively', intensity: false },
  { id: 'wordReveal', label: 'Word Reveal', description: 'Words appear one by one', intensity: true },
  { id: 'karaoke', label: 'Karaoke Highlight', description: 'Highlights each word as it is spoken', intensity: false },
];

export const ANIMATION_IDS = new Set(ANIMATIONS.map((a) => a.id));

export const TEMPLATE_CATEGORIES = [
  { id: 'all', label: 'All' },
  { id: 'social', label: 'Social' },
  { id: 'clean', label: 'Clean' },
  { id: 'cinematic', label: 'Cinematic' },
];

const anim = (type, duration, extra = {}) => ({ type, duration, delay: 0, intensity: 1, fadeOut: false, ...extra });

/** Each template is a partial style merged over DEFAULT_CAPTION_STYLE. */
export const CAPTION_TEMPLATES = [
  {
    id: 'classic',
    name: 'Classic White',
    category: 'clean',
    style: {},
  },
  {
    id: 'viralOrange',
    name: 'Viral Orange',
    category: 'social',
    style: {
      fontFamily: 'Montserrat',
      fontSize: 6.4,
      fontWeight: 900,
      uppercase: true,
      highlightColor: '#FF7A00',
      keywords: 'auto',
      outlineWidth: 0.07,
      shadow: 0.6,
      lineHeight: 1.15,
      position: { x: 0.5, y: 0.7 },
      maxWidth: 0.8,
      animation: anim('pop', 0.3),
    },
  },
  {
    id: 'yellowHighlight',
    name: 'Yellow Highlight',
    category: 'social',
    style: {
      fontFamily: 'Poppins',
      fontSize: 6,
      fontWeight: 800,
      highlightColor: '#FFD60A',
      keywords: 'auto',
      outlineWidth: 0.05,
      shadow: 0.8,
      position: { x: 0.5, y: 0.74 },
      animation: anim('fadeIn', 0.2),
    },
  },
  {
    id: 'cinematic',
    name: 'Cinematic',
    category: 'cinematic',
    style: {
      fontFamily: 'Playfair Display',
      fontSize: 4.6,
      fontWeight: 500,
      italic: true,
      textColor: '#F4EFE6',
      highlightColor: '#E9C46A',
      letterSpacing: 0.02,
      lineHeight: 1.35,
      shadow: 0.9,
      position: { x: 0.5, y: 0.86 },
      maxWidth: 0.78,
      animation: anim('fadeIn', 0.6, { fadeOut: true }),
    },
  },
  {
    id: 'boldCreator',
    name: 'Bold Creator',
    category: 'social',
    style: {
      fontFamily: 'Anton',
      fontSize: 8.6,
      fontWeight: 400,
      uppercase: true,
      highlightColor: '#A3E635',
      keywords: 'auto',
      outlineWidth: 0.09,
      shadow: 0.5,
      letterSpacing: 0.01,
      lineHeight: 1.05,
      position: { x: 0.5, y: 0.62 },
      maxWidth: 0.82,
      animation: anim('bounce', 0.45),
    },
  },
  {
    id: 'minimal',
    name: 'Minimal',
    category: 'clean',
    style: {
      fontFamily: 'Roboto',
      fontSize: 4.2,
      fontWeight: 500,
      shadow: 0,
      boxColor: '#000000',
      boxOpacity: 0.55,
      position: { x: 0.5, y: 0.86 },
      animation: anim('fadeIn', 0.15),
    },
  },
  {
    id: 'karaoke',
    name: 'Karaoke',
    category: 'social',
    style: {
      fontFamily: 'Montserrat',
      fontSize: 6,
      fontWeight: 800,
      highlightColor: '#8B5CF6',
      highlightTextColor: '#FFFFFF',
      highlightStyle: 'background',
      activeWord: true,
      activeScale: 1.06,
      shadow: 0.7,
      position: { x: 0.5, y: 0.72 },
      animation: anim('karaoke', 0.2),
    },
  },
  {
    id: 'podcast',
    name: 'Podcast',
    category: 'social',
    style: {
      fontFamily: 'Oswald',
      fontSize: 6.2,
      fontWeight: 700,
      uppercase: true,
      highlightColor: '#FACC15',
      highlightTextColor: '#111111',
      highlightStyle: 'background',
      keywords: 'auto',
      shadow: 0.6,
      lineHeight: 1.2,
      position: { x: 0.5, y: 0.78 },
      animation: anim('slideUp', 0.3),
    },
  },
  {
    id: 'travelVlog',
    name: 'Travel Vlog',
    category: 'cinematic',
    style: {
      fontFamily: 'Bebas Neue',
      fontSize: 8,
      fontWeight: 400,
      textColor: '#FFFFFF',
      highlightColor: '#FF5C8A',
      highlightFontFamily: 'Playfair Display',
      keywords: 'auto',
      letterSpacing: 0.04,
      lineHeight: 1.05,
      shadow: 0.85,
      position: { x: 0.5, y: 0.5 },
      maxWidth: 0.8,
      animation: anim('zoomIn', 0.45),
    },
  },
  {
    id: 'typewriter',
    name: 'Typewriter',
    category: 'clean',
    style: {
      fontFamily: 'Roboto Mono',
      fontSize: 4.4,
      fontWeight: 500,
      align: 'left',
      shadow: 0,
      boxColor: '#0B0B0E',
      boxOpacity: 0.72,
      position: { x: 0.5, y: 0.82 },
      animation: anim('typewriter', 1.2),
    },
  },
];

export function getTemplate(id) {
  return CAPTION_TEMPLATES.find((t) => t.id === id) ?? null;
}

/** Full style for a template (defaults + template overrides). */
export function templateStyle(id) {
  const template = getTemplate(id) ?? CAPTION_TEMPLATES[0];
  return {
    ...DEFAULT_CAPTION_STYLE,
    ...template.style,
    templateId: template.id,
    position: { ...DEFAULT_CAPTION_STYLE.position, ...template.style.position },
    animation: { ...DEFAULT_CAPTION_STYLE.animation, ...template.style.animation },
  };
}
