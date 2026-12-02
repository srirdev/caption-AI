/**
 * Builds the render specification (v1) for the exporter.
 *
 * The spec is measured, not re-derived: every caption and text overlay is
 * mounted offscreen with the same <StyledCaption> component and CSS as the
 * live preview, inside a stage of the exact output size, and the browser's
 * own layout (word boxes, baselines, line breaks, clamped position) and
 * computed styles are read back. The backend (backend/app/render) draws
 * exactly that with libass, sampling the same animation maths per frame.
 * Schema: see backend/app/render/spec.py.
 */
import { createRoot } from 'react-dom/client';
import { flushSync } from 'react-dom';
import StyledCaption from '../components/captions/StyledCaption';
import { graphemes } from './captionAnimation';
import { buildWordModels, resolveCaptionStyle } from './captionStyleUtils';

export const SPEC_VERSION = 1;
const EDGE = 0.02; // same edge margin as CaptionBox.place() in CaptionOverlay.jsx

// Fully revealed, no active word: the neutral state that gets measured.
const STATIC_SOURCE = { now: () => -1e9, settled: () => true, subscribe: () => () => {} };

const clamp = (value, min, max) => (max < min ? (min + max) / 2 : Math.min(max, Math.max(min, value)));
const round2 = (v) => Math.round(v * 100) / 100;

/** "rgb(1, 2, 3)" / "rgba(1, 2, 3, 0.5)" -> [1, 2, 3, 0.5]; transparent -> null. */
export function parseColor(value) {
  const match = /rgba?\(([^)]+)\)/.exec(value ?? '');
  if (!match) return null;
  const parts = match[1].split(/[\s,/]+/).filter(Boolean).map(Number);
  const color = [parts[0], parts[1], parts[2], parts.length > 3 ? parts[3] : 1];
  return color[3] > 0 ? color : null;
}

/** Splits a computed text-shadow list ("rgba(…) 0px 2px 4px, …") into objects. */
export function parseShadows(value) {
  if (!value || value === 'none') return [];
  const shadows = [];
  let depth = 0;
  let current = '';
  for (const ch of value) {
    if (ch === '(') depth += 1;
    if (ch === ')') depth -= 1;
    if (ch === ',' && depth === 0) {
      shadows.push(current);
      current = '';
    } else current += ch;
  }
  shadows.push(current);
  return shadows
    .map((s) => {
      const color = parseColor(s);
      const lengths = s.replace(/rgba?\([^)]*\)/, '').trim().split(/\s+/).map(parseFloat);
      return color ? { x: round2(lengths[0] || 0), y: round2(lengths[1] || 0), blur: round2(lengths[2] || 0), color } : null;
    })
    .filter(Boolean);
}

const firstFamily = (stack) => stack.split(',')[0].trim().replace(/^["']|["']$/g, '');

/** Time ranges in which each caption is the one shown (later captions win overlaps, like findActiveCaption). */
export function captionWindows(captions) {
  return captions.map((caption, i) => {
    let windows = [[caption.start, caption.end]];
    for (const later of captions.slice(i + 1)) {
      windows = windows.flatMap(([s, e]) => {
        if (later.end <= s || later.start >= e) return [[s, e]];
        return [[s, later.start], [later.end, e]].filter(([a, b]) => b - a > 1e-6);
      });
    }
    return windows;
  });
}

function measureWord(el, model, sr, needsActive, lang) {
  el.style.transition = 'none'; // read final values, not mid-transition ones
  const cs = getComputedStyle(el);
  const rect = el.getBoundingClientRect();

  // A zero-size inline-block sits on the baseline at the start of the text.
  const marker = document.createElement('span');
  marker.style.cssText = 'display:inline-block;width:0;height:0;padding:0;margin:0;vertical-align:baseline';
  el.insertBefore(marker, el.firstChild);
  const mr = marker.getBoundingClientRect();
  marker.remove();

  const text = cs.textTransform === 'uppercase' ? model.text.toLocaleUpperCase(lang) : model.text;
  const strokeWidth = parseFloat(cs.webkitTextStrokeWidth) || 0;
  const word = {
    text,
    graphemes: graphemes(text),
    start: model.start,
    end: model.end,
    x: round2(rect.left - sr.left),
    y: round2(rect.top - sr.top),
    w: round2(rect.width),
    h: round2(rect.height),
    penX: round2(mr.left - sr.left),
    baseline: round2(mr.top - sr.top),
    font: { family: firstFamily(cs.fontFamily), weight: parseInt(cs.fontWeight, 10) || 400, italic: cs.fontStyle !== 'normal' },
    sizePx: round2(parseFloat(cs.fontSize)),
    letterSpacingPx: cs.letterSpacing === 'normal' ? 0 : round2(parseFloat(cs.letterSpacing) || 0),
    underline: cs.textDecorationLine.includes('underline'),
    color: parseColor(cs.color) ?? [255, 255, 255, 0],
    background: parseColor(cs.backgroundColor),
    radius: round2(parseFloat(cs.borderTopLeftRadius) || 0),
    // paint-order: stroke fill → only the outer half of the stroke is visible.
    stroke: strokeWidth > 0 ? { width: round2(strokeWidth / 2), color: parseColor(cs.webkitTextStrokeColor) ?? [0, 0, 0, 1] } : null,
    shadows: parseShadows(cs.textShadow),
    active: null,
  };
  if (needsActive) {
    el.dataset.state = 'active';
    const active = getComputedStyle(el);
    word.active = {
      color: parseColor(active.color) ?? word.color,
      background: parseColor(active.backgroundColor),
      scale: active.scale && active.scale !== 'none' ? parseFloat(active.scale) : 1,
    };
    delete el.dataset.state;
  }
  return word;
}

/**
 * @param {object} p
 * @param {Array} p.captions  speech captions (sorted)
 * @param {Array} p.overlays  creative text overlays (preview order)
 * @param {object} p.globalStyle
 * @param {{width:number,height:number}} p.output  export frame size
 * @param {string} [p.lang]
 * @param {number} [p.duration]
 */
export async function buildRenderSpec({ captions, overlays, globalStyle, output, lang, duration = Infinity }) {
  const windows = captionWindows(captions);
  const entries = [
    ...captions.map((c, i) => ({ item: c, kind: 'caption', windows: windows[i] })),
    ...overlays.map((o) => ({ item: o, kind: 'overlay', windows: [[o.start, o.end]] })),
  ]
    .map((e) => ({ ...e, windows: e.windows.map(([s, t]) => [Math.max(0, s), Math.min(t, duration)]).filter(([s, t]) => t > s) }))
    .filter((e) => e.item.text.trim() && e.windows.length > 0);

  const stage = document.createElement('div');
  stage.className = 'cc-stage';
  stage.setAttribute('aria-hidden', 'true');
  Object.assign(stage.style, {
    position: 'fixed', left: '-100000px', top: '0', width: `${output.width}px`, height: `${output.height}px`,
    visibility: 'hidden', pointerEvents: 'none', overflow: 'hidden',
  });
  document.body.appendChild(stage);

  const mounted = [];
  try {
    // 1. Mount every item exactly as CaptionBox does.
    for (const entry of entries) {
      const style = resolveCaptionStyle(globalStyle, entry.item);
      const box = document.createElement('div');
      Object.assign(box.style, { position: 'absolute', left: '0', top: '0', width: 'max-content', maxWidth: `${style.maxWidth * 100}%`, textAlign: style.align });
      stage.appendChild(box);
      const root = createRoot(box);
      flushSync(() => root.render(<StyledCaption caption={entry.item} style={style} source={STATIC_SOURCE} lang={lang} />));
      // Clear the static frame's inline animation state so the neutral look is measured.
      box.querySelectorAll('[data-cc-anim]').forEach((el) => { el.style.opacity = ''; el.style.transform = ''; });
      box.querySelectorAll('[data-cc-word]').forEach((el) => {
        delete el.dataset.state;
        el.style.opacity = '';
        el.style.translate = '';
      });
      mounted.push({ ...entry, style, box, root });
    }

    // 2. Make sure the exact font files (incl. Tamil/Indic subsets) are loaded before measuring.
    const loads = new Map();
    for (const { box } of mounted) {
      box.querySelectorAll('[data-cc-word]').forEach((el) => {
        const cs = getComputedStyle(el);
        const key = `${cs.fontStyle} ${cs.fontWeight} 16px ${cs.fontFamily}`;
        loads.set(key, (loads.get(key) ?? '') + el.textContent);
      });
    }
    await Promise.all([...loads].map(([font, text]) => document.fonts.load(font, text).catch(() => [])));
    await document.fonts.ready;

    // 3. Place (same clamp as the preview) and measure.
    const sr = stage.getBoundingClientRect();
    const W = output.width;
    const H = output.height;
    const pad = Math.min(W, H) * EDGE;
    return {
      version: SPEC_VERSION,
      output: { width: W, height: H },
      items: mounted.map(({ item, kind, windows: itemWindows, style, box }) => {
        const pos = style.position;
        const w = box.offsetWidth;
        const h = box.offsetHeight;
        box.style.left = `${clamp(pos.x * W - w / 2, pad, W - w - pad)}px`;
        box.style.top = `${clamp(pos.y * H - h / 2, pad, H - h - pad)}px`;

        const ccBox = box.querySelector('.cc-box');
        const bcs = getComputedStyle(ccBox);
        const br = ccBox.getBoundingClientRect();
        const models = buildWordModels(item, style).flat();
        const needsActive = style.activeWord || style.animation.type === 'karaoke';
        const words = [...ccBox.querySelectorAll('[data-cc-word]')].map((el, i) => measureWord(el, models[i], sr, needsActive, lang));
        return {
          id: item.id,
          kind,
          start: item.start,
          end: item.end,
          windows: itemWindows,
          animation: { ...style.animation },
          activeWord: Boolean(style.activeWord),
          emPx: round2(parseFloat(bcs.fontSize)),
          origin: [round2(br.left - sr.left + br.width * 0.5), round2(br.top - sr.top + br.height * 0.6)],
          box: {
            x: round2(br.left - sr.left), y: round2(br.top - sr.top), w: round2(br.width), h: round2(br.height),
            radius: round2(parseFloat(bcs.borderTopLeftRadius) || 0),
            background: parseColor(bcs.backgroundColor),
          },
          words,
        };
      }),
    };
  } finally {
    mounted.forEach(({ root }) => root.unmount());
    stage.remove();
  }
}
