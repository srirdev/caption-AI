// Caption font families. Every stack falls back to Noto Sans Indic fonts so
// Tamil, Hindi, Malayalam, Telugu and Kannada render even when the display
// font has no glyphs for those scripts (e.g. Bebas Neue, Anton).
const INDIC_FALLBACK =
  "'Noto Sans Tamil', 'Noto Sans Devanagari', 'Noto Sans Malayalam', 'Noto Sans Telugu', 'Noto Sans Kannada', 'Nirmala UI'";

export const CAPTION_FONTS = [
  { id: 'Poppins', label: 'Poppins', generic: 'sans-serif' },
  { id: 'Montserrat', label: 'Montserrat', generic: 'sans-serif' },
  { id: 'Roboto', label: 'Roboto', generic: 'sans-serif' },
  { id: 'Arial', label: 'Arial', generic: 'sans-serif' },
  { id: 'Open Sans', label: 'Open Sans', generic: 'sans-serif' },
  { id: 'Bebas Neue', label: 'Bebas Neue', generic: 'sans-serif' },
  { id: 'Anton', label: 'Anton', generic: 'sans-serif' },
  { id: 'Oswald', label: 'Oswald', generic: 'sans-serif' },
  { id: 'Playfair Display', label: 'Playfair Display', generic: 'serif' },
  { id: 'Noto Sans Tamil', label: 'Noto Sans Tamil', generic: 'sans-serif' },
  { id: 'Roboto Mono', label: 'Roboto Mono', generic: 'monospace' },
];

const byId = Object.fromEntries(CAPTION_FONTS.map((font) => [font.id, font]));

/** CSS font-family stack for a caption font id. */
export function fontStack(id) {
  const font = byId[id] ?? byId.Poppins;
  return `'${font.id}', ${INDIC_FALLBACK}, ${font.generic}`;
}
