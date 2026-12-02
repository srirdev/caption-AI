// Mirrors backend/app/suggestions.py.

export const TEXT_TYPES = [
  { id: 'opening_hook', label: 'Opening Hook', short: 'Hook' },
  { id: 'main_title', label: 'Main Title', short: 'Title' },
  { id: 'scene_highlight', label: 'Scene Highlight', short: 'Highlight' },
  { id: 'storytelling', label: 'Storytelling', short: 'Story' },
  { id: 'emotional', label: 'Emotional Text', short: 'Emotional' },
  { id: 'closing', label: 'Closing Text', short: 'Closing' },
  { id: 'call_to_action', label: 'Call to Action', short: 'CTA' },
];

export const WRITING_STYLES = [
  { id: 'cinematic', label: 'Cinematic' },
  { id: 'viral', label: 'Viral Social Media' },
  { id: 'minimal', label: 'Minimal' },
  { id: 'professional', label: 'Professional' },
  { id: 'casual_vlog', label: 'Casual Vlog' },
  { id: 'travel', label: 'Travel' },
  { id: 'inspirational', label: 'Inspirational' },
  { id: 'funny', label: 'Funny' },
];

export const TONES = [
  { id: 'exciting', label: 'Exciting' },
  { id: 'emotional', label: 'Emotional' },
  { id: 'informative', label: 'Informative' },
  { id: 'dramatic', label: 'Dramatic' },
  { id: 'friendly', label: 'Friendly' },
  { id: 'humorous', label: 'Humorous' },
];

export const DEFAULT_GENERATION_SETTINGS = {
  textType: 'opening_hook',
  style: 'cinematic',
  tone: 'exciting',
  language: 'en',
  count: 4,
  instructions: '',
};

/** Vertical placement (normalized) for each text type – inside the title-safe area, clear of bottom captions. */
export const OVERLAY_POSITIONS = {
  opening_hook: { x: 0.5, y: 0.3 },
  main_title: { x: 0.5, y: 0.3 },
  scene_highlight: { x: 0.5, y: 0.16 },
  storytelling: { x: 0.5, y: 0.2 },
  emotional: { x: 0.5, y: 0.5 },
  closing: { x: 0.5, y: 0.42 },
  call_to_action: { x: 0.5, y: 0.6 },
};

export function textTypeLabel(id) {
  return TEXT_TYPES.find((t) => t.id === id)?.label ?? id;
}
