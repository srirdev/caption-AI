/**
 * Helpers for caption styling. Kept separate from captionUtils so caption
 * content/timing logic and visual styling stay independent.
 *
 * Per-caption styling lives under `caption.styling` (all optional):
 * {
 *   style:    partial global style – overrides for this caption only,
 *   position: { x, y } | null      – normalized position override,
 *   words:    { [tokenIndex]: WordStyle }
 * }
 *
 * WordStyle (all optional except text):
 * { text, color, fontFamily, fontScale, bold, italic, underline,
 *   background, outlineColor, outlineWidth, shadow, emphasis }
 *
 * Word styles are keyed by the word's position in the whitespace-tokenized
 * caption text. `text` is stored so styles can follow their word when the
 * caption text is edited, split or merged.
 */

import { fontStack } from '../data/captionFonts';

const STOP_WORDS = new Set(
  `a an and are as at be but by for from has have he her his i if in into is it its me my of on or our she so
  that the their them they this to us was we were what when where which who will with you your just like
  really very can do does did dont im its youre thats then than there here about also all get got`.split(/\s+/),
);

export const tokenize = (text) => text.trim().split(/\s+/).filter(Boolean);

/** Splits text into lines of tokens, keeping a global token index. */
export function tokenizeLines(text) {
  let index = 0;
  return text
    .trim()
    .split(/\n+/)
    .map((line) => tokenize(line).map((word) => ({ text: word, index: index++ })))
    .filter((line) => line.length > 0);
}

/** Engine word timings, only when they still line up with the caption text. */
export function getWordTimings(caption) {
  const words = caption.words ?? [];
  if (words.length === 0) return null;
  return words.length === tokenize(caption.text).length ? words : null;
}

export function hasWordTimings(caption) {
  return getWordTimings(caption) !== null;
}

const lettersOf = (word) => word.replace(/[^\p{L}\p{N}\p{M}]/gu, '');

/** Picks one keyword per caption: the longest non-stop word (later wins ties). */
export function pickAutoKeyword(tokens) {
  let best = -1;
  let bestLength = 2;
  tokens.forEach((token, index) => {
    const letters = lettersOf(token);
    if (STOP_WORDS.has(letters.toLowerCase())) return;
    const length = [...letters].length;
    if (length >= bestLength) {
      best = index;
      bestLength = length;
    }
  });
  return best;
}

/** Merges a partial style over a full style (position/animation merged one level deep). */
export function mergeStyle(base, override) {
  if (!override) return base;
  return {
    ...base,
    ...override,
    position: { ...base.position, ...override.position },
    animation: { ...base.animation, ...override.animation },
  };
}

/** Effective style for one caption: global → caption override → position override. */
export function resolveCaptionStyle(globalStyle, caption) {
  const styling = caption?.styling;
  if (!styling) return globalStyle;
  const merged = mergeStyle(globalStyle, styling.style);
  return styling.position ? { ...merged, position: styling.position } : merged;
}

const isEmpty = (value) => !value || Object.keys(value).length === 0;

/** Drops empty pieces so unstyled captions carry no `styling` at all. */
export function cleanStyling(styling) {
  if (!styling) return undefined;
  const next = {};
  if (!isEmpty(styling.style)) next.style = styling.style;
  if (styling.position) next.position = styling.position;
  if (!isEmpty(styling.words)) next.words = styling.words;
  return isEmpty(next) ? undefined : next;
}

/**
 * Moves word styles from oldText to newText. Same word count → styles stay at
 * their index (in-place correction). Otherwise each style follows the first
 * unclaimed token with the same text, nearest to where it was.
 */
export function remapWordStyles(words, oldText, newText) {
  if (isEmpty(words) || oldText === newText) return words;
  const oldTokens = tokenize(oldText);
  const newTokens = tokenize(newText);
  const result = {};

  if (oldTokens.length === newTokens.length) {
    for (const [key, style] of Object.entries(words)) {
      const index = Number(key);
      if (index < newTokens.length) result[index] = { ...style, text: newTokens[index] };
    }
    return result;
  }

  const claimed = new Set();
  const entries = Object.entries(words).sort(([a], [b]) => a - b);
  for (const [key, style] of entries) {
    const from = Number(key);
    let match = -1;
    for (let distance = 0; distance < newTokens.length && match === -1; distance += 1) {
      for (const candidate of [from - distance, from + distance]) {
        if (candidate >= 0 && candidate < newTokens.length && !claimed.has(candidate) && newTokens[candidate] === style.text) {
          match = candidate;
          break;
        }
      }
    }
    if (match !== -1) {
      claimed.add(match);
      result[match] = style;
    }
  }
  return result;
}

/** Applies a text change to a caption's styling. */
export function restyleForText(styling, oldText, newText) {
  if (!styling?.words) return styling;
  return cleanStyling({ ...styling, words: remapWordStyles(styling.words, oldText, newText) });
}

/** Splits styling at a token index: [left, right]. */
export function splitStyling(styling, leftCount) {
  if (!styling) return [undefined, undefined];
  const left = {};
  const right = {};
  for (const [key, style] of Object.entries(styling.words ?? {})) {
    const index = Number(key);
    if (index < leftCount) left[index] = style;
    else right[index - leftCount] = style;
  }
  return [
    cleanStyling({ ...styling, words: left }),
    cleanStyling({ ...styling, words: right }),
  ];
}

/** Joins styling of two captions; the first caption's style/position win. */
export function mergeStyling(first, firstTokenCount, second) {
  if (!first && !second) return undefined;
  const words = { ...(first?.words ?? {}) };
  for (const [key, style] of Object.entries(second?.words ?? {})) {
    words[Number(key) + firstTokenCount] = style;
  }
  return cleanStyling({ ...(second ?? {}), ...(first ?? {}), words });
}

/** Builds the render model for each word of a caption. */
export function buildWordModels(caption, style) {
  const lines = tokenizeLines(caption.text);
  const tokens = lines.flat().map((w) => w.text);
  const timings = getWordTimings(caption);
  const overrides = caption.styling?.words ?? {};
  const autoKeyword = style.keywords === 'auto' ? pickAutoKeyword(tokens) : -1;

  return lines.map((line) =>
    line.map(({ text, index }) => {
      const override = overrides[index] ?? null;
      // An explicit per-word choice always beats the automatic pick.
      const isKeyword = override?.emphasis ?? index === autoKeyword;
      return {
        text,
        index,
        start: timings?.[index]?.start ?? null,
        end: timings?.[index]?.end ?? null,
        isKeyword,
        override,
      };
    }),
  );
}

export function hexToRgba(hex, alpha) {
  const value = hex.replace('#', '');
  const full = value.length === 3 ? [...value].map((c) => c + c).join('') : value;
  const n = parseInt(full, 16);
  return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${alpha})`;
}

/** text-shadow for an intensity 0–1 (soft glow + small drop for legibility). */
export function shadowCss(intensity) {
  if (!intensity) return 'none';
  const a = Math.min(1, intensity);
  return `0 0.05em 0.12em rgba(0,0,0,${(a * 0.9).toFixed(2)}), 0 0.1em 0.5em rgba(0,0,0,${(a * 0.6).toFixed(2)})`;
}

/** CSS for the caption block (inherited by its words). */
export function captionBlockCss(style) {
  return {
    fontFamily: fontStack(style.fontFamily),
    fontSize: `${style.fontSize}cqmin`,
    fontWeight: style.fontWeight,
    fontStyle: style.italic ? 'italic' : 'normal',
    '--cc-underline': style.underline ? 'underline' : 'none',
    textTransform: style.uppercase ? 'uppercase' : 'none',
    letterSpacing: `${style.letterSpacing}em`,
    lineHeight: style.lineHeight,
    textAlign: style.align,
    backgroundColor: style.boxOpacity > 0 ? hexToRgba(style.boxColor, style.boxOpacity) : 'transparent',
    padding: style.boxOpacity > 0 ? '0.2em 0.45em' : '0.1em 0.15em',
    '--cc-color': style.textColor,
    '--cc-stroke': `${style.outlineWidth * 2}em`,
    '--cc-stroke-color': style.outlineColor,
    '--cc-shadow': shadowCss(style.shadow),
    '--cc-active-color': style.highlightStyle === 'background' ? style.highlightTextColor : style.highlightColor,
    '--cc-active-bg': style.highlightStyle === 'background' ? style.highlightColor : 'transparent',
    '--cc-active-scale': style.activeScale,
  };
}

/** Inline CSS for a single word: keyword styling, then the user's word override. */
export function wordCss(word, style) {
  const css = {};
  if (word.isKeyword) {
    if (style.highlightStyle === 'background') {
      css['--cc-color'] = style.highlightTextColor;
      css['--cc-bg'] = style.highlightColor;
    } else {
      css['--cc-color'] = style.highlightColor;
    }
    if (style.highlightFontFamily) css.fontFamily = fontStack(style.highlightFontFamily);
  }

  const o = word.override;
  if (o) {
    if (o.color) css['--cc-color'] = o.color;
    if (o.fontFamily) css.fontFamily = fontStack(o.fontFamily);
    if (o.fontScale) css.fontSize = `${o.fontScale}em`;
    if (o.bold != null) css.fontWeight = o.bold ? 800 : 400;
    if (o.italic != null) css.fontStyle = o.italic ? 'italic' : 'normal';
    if (o.underline != null) css['--cc-underline'] = o.underline ? 'underline' : 'none';
    if (o.background) css['--cc-bg'] = o.background;
    if (o.outlineWidth != null) css['--cc-stroke'] = `${o.outlineWidth * 2}em`;
    if (o.outlineColor) css['--cc-stroke-color'] = o.outlineColor;
    if (o.shadow != null) css['--cc-shadow'] = shadowCss(o.shadow);
  }
  return css;
}

const compact = (obj) => Object.fromEntries(Object.entries(obj).filter(([, v]) => v !== undefined && v !== null));

/** Caption-level style override. `patch` null clears it; undefined/null values remove keys. */
export function withCaptionStyle(caption, patch) {
  const styling = caption.styling ?? {};
  const style = patch === null ? undefined : compact({ ...styling.style, ...patch });
  return { ...caption, styling: cleanStyling({ ...styling, style }) };
}

export function withCaptionPosition(caption, position) {
  return { ...caption, styling: cleanStyling({ ...(caption.styling ?? {}), position }) };
}

/** Word-level override. `patch` null resets the word. */
export function withWordStyle(caption, index, patch) {
  const styling = caption.styling ?? {};
  const words = { ...(styling.words ?? {}) };
  if (patch === null) {
    delete words[index];
  } else {
    const text = tokenize(caption.text)[index];
    if (text === undefined) return caption;
    const next = compact({ ...words[index], ...patch, text });
    if (Object.keys(next).length <= 1) delete words[index];
    else words[index] = next;
  }
  return { ...caption, styling: cleanStyling({ ...styling, words }) };
}
