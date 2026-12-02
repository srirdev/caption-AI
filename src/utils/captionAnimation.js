/**
 * Pure animation maths. Every frame is derived from the video's current time
 * and the caption's own timestamps, so pausing freezes the animation, seeking
 * shows the correct frame, and an active caption never restarts.
 *
 * Word-level effects use the engine's word timings when they exist. Without
 * them, Typewriter and Word Reveal are paced evenly across the animation
 * duration (a visual effect only – no timestamps are invented), and
 * karaoke/active-word highlighting is simply not shown.
 *
 * `settled` (used while the video is paused) shows the fully revealed caption
 * so it can be styled; active-word highlighting still follows the time.
 */

const clamp01 = (v) => Math.min(1, Math.max(0, v));
const easeOutCubic = (p) => 1 - (1 - p) ** 3;
const easeOutBack = (p) => {
  const c1 = 1.70158;
  const c3 = c1 + 1;
  return 1 + c3 * (p - 1) ** 3 + c1 * (p - 1) ** 2;
};
const easeOutBounce = (p) => {
  const n = 7.5625;
  const d = 2.75;
  if (p < 1 / d) return n * p * p;
  if (p < 2 / d) return n * (p -= 1.5 / d) * p + 0.75;
  if (p < 2.5 / d) return n * (p -= 2.25 / d) * p + 0.9375;
  return n * (p -= 2.625 / d) * p + 0.984375;
};

const ENTRANCES = new Set(['fadeIn', 'pop', 'bounce', 'zoomIn', 'slideUp', 'slideDown']);
const WORD_REVEAL_FADE = 0.18; // seconds each word takes to appear
const UPCOMING_OPACITY = 0.55; // karaoke: words not yet spoken

/**
 * @param {number} t          current playback time (s)
 * @param {{start,end}} span  caption timing
 * @param {Array<{start,end,graphemes}>} words  flat word list
 * @param {object} style      resolved caption style
 * @param {boolean} settled   skip entrance/exit/reveal effects
 * @returns {{ opacity, transform, words: Array<{state, opacity, translate, chars}> }}
 */
export function computeCaptionFrame(t, span, words, style, settled = false) {
  const { type, duration, delay, intensity, fadeOut } = style.animation;
  const T = t - span.start;
  const D = span.end - span.start;
  const d = Math.max(duration, 0.01);
  const k = intensity ?? 1;

  // ---- Caption-level entrance / exit ----
  let opacity = 1;
  let scale = 1;
  let translateY = 0; // em

  if (settled) {
    // Fully visible.
  } else if (ENTRANCES.has(type)) {
    if (T < delay) {
      opacity = 0;
    } else {
      const p = clamp01((T - delay) / d);
      switch (type) {
        case 'fadeIn':
          opacity = easeOutCubic(p);
          break;
        case 'pop':
          scale = 1 - 0.4 * k + 0.4 * k * easeOutBack(p);
          opacity = clamp01(p * 3);
          break;
        case 'bounce':
          translateY = -(1 - easeOutBounce(p)) * 0.9 * k;
          opacity = clamp01(p * 4);
          break;
        case 'zoomIn':
          scale = 1 - 0.55 * k + 0.55 * k * easeOutCubic(p);
          opacity = easeOutCubic(p);
          break;
        case 'slideUp':
          translateY = (1 - easeOutCubic(p)) * 1.2 * k;
          opacity = easeOutCubic(p);
          break;
        case 'slideDown':
          translateY = -(1 - easeOutCubic(p)) * 1.2 * k;
          opacity = easeOutCubic(p);
          break;
        default:
      }
    }
  } else if (delay > 0 && T < delay && type !== 'fadeOut') {
    opacity = 0;
  }

  if (!settled && (type === 'fadeOut' || fadeOut)) {
    opacity *= clamp01((D - T) / d);
  }

  // ---- Word-level ----
  const timed = words.length > 0 && words.every((w) => w.start != null);
  const highlightActive = timed && (style.activeWord || type === 'karaoke');
  let activeIndex = -1;
  if (highlightActive) {
    for (let i = 0; i < words.length; i += 1) {
      if (t >= words[i].start) activeIndex = i;
      else break;
    }
  }

  let typedBudget = null;
  if (type === 'typewriter' && !timed && !settled) {
    const total = words.reduce((sum, w) => sum + w.graphemes, 0);
    typedBudget = T < delay ? 0 : Math.floor(total * clamp01((T - delay) / d) + 1e-6);
  }

  const wordFrames = words.map((word, i) => {
    let state = null;
    if (highlightActive) {
      state = i === activeIndex ? 'active' : i < activeIndex ? 'past' : 'future';
    }

    let wordOpacity = 1;
    let translate = 0;
    if (type === 'karaoke' && state === 'future') wordOpacity = UPCOMING_OPACITY;

    if (type === 'wordReveal' && !settled) {
      const revealAt = timed ? word.start : span.start + delay + (i * d) / words.length;
      const p = clamp01((t - revealAt) / WORD_REVEAL_FADE);
      wordOpacity = p;
      translate = (1 - easeOutCubic(p)) * 0.35 * k;
    }

    let chars = null;
    if (type === 'typewriter') {
      if (settled) {
        chars = word.graphemes;
      } else if (timed) {
        const length = Math.max(word.end - word.start, 0.05);
        chars = t < word.start ? 0 : Math.ceil(word.graphemes * clamp01((t - word.start) / length));
      } else {
        chars = Math.min(word.graphemes, typedBudget);
        typedBudget -= chars;
      }
    }

    return { state, opacity: wordOpacity, translate, chars };
  });

  const transform =
    scale === 1 && translateY === 0 ? 'none' : `translateY(${translateY.toFixed(3)}em) scale(${scale.toFixed(3)})`;

  return { opacity, transform, words: wordFrames };
}

/** Splits text into user-perceived characters (keeps Tamil/Indic clusters intact). */
const segmenter =
  typeof Intl !== 'undefined' && Intl.Segmenter ? new Intl.Segmenter(undefined, { granularity: 'grapheme' }) : null;

export function graphemes(text) {
  return segmenter ? Array.from(segmenter.segment(text), (s) => s.segment) : Array.from(text);
}
