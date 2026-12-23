/**
 * Pure helpers for caption segments.
 *
 * Caption shape:
 * {
 *   id: 'caption_001',
 *   start: 1.2, end: 3.8,          // seconds
 *   text: 'Welcome back!',
 *   words: [{ text, start, end, probability }],  // engine word timings, or []
 *   source: 'ai' | 'manual',
 *   original: { text, start, end, words } | null // AI version, for reset
 *   styling?: { style, position, words }   // visual overrides (see captionStyleUtils)
 * }
 *
 * `words` is cleared whenever the text no longer matches the AI text, so word
 * timings are never attached to words the engine did not produce.
 */

import { mergeStyling, restyleForText, splitStyling } from './captionStyleUtils';

export const MIN_CAPTION_DURATION = 0.1;
const DEFAULT_NEW_CAPTION_DURATION = 2;

const round = (value) => Math.round(value * 1000) / 1000;

export function sortCaptions(captions) {
  return [...captions].sort((a, b) => a.start - b.start || a.end - b.end);
}

export function formatCaptionId(sequence) {
  return `caption_${String(sequence).padStart(3, '0')}`;
}

export function nextSequence(captions) {
  return (
    captions.reduce((max, caption) => {
      const match = /^caption_(\d+)$/.exec(caption.id);
      return match ? Math.max(max, Number(match[1])) : max;
    }, 0) + 1
  );
}

/** Converts API captions into editor captions, remembering the AI version. */
export function fromApiCaptions(apiCaptions) {
  return sortCaptions(
    apiCaptions.map((caption) => ({
      id: caption.id,
      original_text: caption.original_text,
      inspectionFlag: Boolean(caption.inspection_flag),
      start: caption.start,
      end: caption.end,
      text: caption.text,
      words: caption.words ?? [],
      source: caption.source ?? 'ai',
      original: {
        text: caption.text,
        start: caption.start,
        end: caption.end,
        words: caption.words ?? [],
      },
    })),
  );
}

export function isEdited(caption) {
  const { original } = caption;
  if (!original) return false;
  return (
    caption.text !== original.text || caption.start !== original.start || caption.end !== original.end
  );
}

export function canReset(caption) {
  return Boolean(caption.original) && isEdited(caption);
}

export function resetCaption(caption) {
  if (!caption.original) return caption;
  const { text, start, end, words } = caption.original;
  return { ...caption, text, start, end, words, styling: restyleForText(caption.styling, caption.text, text) };
}

export function updateCaptionText(caption, text) {
  const matchesOriginal = caption.original && text === caption.original.text;
  return {
    ...caption,
    text,
    words: matchesOriginal ? caption.original.words : [],
    styling: restyleForText(caption.styling, caption.text, text),
  };
}

/** Returns an error message, or null when the timing is valid. */
export function validateTiming(start, end, duration) {
  if (!Number.isFinite(start) || !Number.isFinite(end)) return 'Enter a valid time.';
  if (start < 0) return 'Start time cannot be negative.';
  if (end <= start) return 'End time must be after the start time.';
  if (end - start < MIN_CAPTION_DURATION) return 'Captions must be at least 0.1 s long.';
  if (Number.isFinite(duration) && duration > 0 && end > duration + 0.001) {
    return `End time cannot be after the end of the video (${formatTimestamp(duration)}).`;
  }
  return null;
}

/** Finds captions that overlap the given one. */
export function findOverlaps(captions, caption) {
  return captions.filter(
    (other) => other.id !== caption.id && other.start < caption.end && other.end > caption.start,
  );
}

/** Returns the caption that should be visible at `time`, or null. */
export function findActiveCaption(captions, time) {
  let active = null;
  for (const caption of captions) {
    if (caption.start > time) break;
    if (time < caption.end) active = caption; // Later starts win when captions overlap.
  }
  return active;
}

/** Creates an empty manual caption at `time` that fits inside the video. */
export function createCaption(id, time, duration) {
  const limit = Number.isFinite(duration) && duration > 0 ? duration : Infinity;
  let start = Math.max(0, Math.min(time, limit));
  let end = Math.min(start + DEFAULT_NEW_CAPTION_DURATION, limit);
  if (end - start < 0.5) {
    start = Math.max(0, end - DEFAULT_NEW_CAPTION_DURATION);
  }
  return {
    id,
    start: round(start),
    end: round(end),
    text: '',
    words: [],
    source: 'manual',
    original: null,
  };
}

/** Moves an index to the nearest whitespace so words are never cut in half. */
function snapToWordBoundary(text, index) {
  if (index <= 0 || index >= text.length || /\s/.test(text[index]) || /\s/.test(text[index - 1])) {
    return index;
  }
  let left = index;
  let right = index;
  while (left > 0 && !/\s/.test(text[left - 1])) left -= 1;
  while (right < text.length && !/\s/.test(text[right])) right += 1;
  if (left === 0) return right;
  if (right === text.length) return left;
  return index - left <= right - index ? left : right;
}

function middleBoundary(text) {
  return snapToWordBoundary(text, Math.floor(text.length / 2));
}

const tokenize = (text) => text.trim().split(/\s+/).filter(Boolean);

/**
 * Splits a caption at a character index (snapped to a word boundary).
 * The split time comes from the engine's word timestamps when they still
 * match the text; otherwise it is estimated from the text length.
 *
 * Returns [first, second] or throws an Error with a user-facing message.
 */
export function splitCaption(caption, charIndex, secondId) {
  const text = caption.text;
  let index = Number.isInteger(charIndex) ? charIndex : -1;
  if (index <= 0 || index >= text.trim().length) index = middleBoundary(text);
  else index = snapToWordBoundary(text, index);

  const leftText = text.slice(0, index).trim();
  const rightText = text.slice(index).trim();
  if (!leftText || !rightText) {
    throw new Error('Place the cursor between two words to split this caption.');
  }

  const words = caption.words ?? [];
  const leftCount = tokenize(leftText).length;
  const [leftStyling, rightStyling] = splitStyling(caption.styling, leftCount);
  const wordsMatch = words.length > 0 && words.length === tokenize(text).length;

  if (wordsMatch) {
    const leftWords = words.slice(0, leftCount);
    const rightWords = words.slice(leftCount);
    const splitTime = round((leftWords.at(-1).end + rightWords[0].start) / 2);
    const firstEnd = Math.max(splitTime, caption.start + MIN_CAPTION_DURATION);
    const secondStart = Math.min(splitTime, caption.end - MIN_CAPTION_DURATION);
    // Both halves are still exactly what the engine produced, so they keep a reset point.
    const first = { ...caption, end: round(firstEnd), text: leftText, words: leftWords, styling: leftStyling };
    const second = {
      ...caption,
      id: secondId,
      start: round(secondStart),
      text: rightText,
      words: rightWords,
      styling: rightStyling,
    };
    first.original = caption.original && !isEdited(caption) ? snapshot(first) : null;
    second.original = caption.original && !isEdited(caption) ? snapshot(second) : null;
    return [first, second];
  }

  const ratio = leftText.length / (leftText.length + rightText.length);
  const splitTime = round(caption.start + (caption.end - caption.start) * ratio);
  return [
    { ...caption, end: splitTime, text: leftText, words: [], original: null, styling: leftStyling },
    { ...caption, id: secondId, start: splitTime, text: rightText, words: [], original: null, styling: rightStyling },
  ];
}

function snapshot(caption) {
  return { text: caption.text, start: caption.start, end: caption.end, words: caption.words };
}

/** Merges two adjacent captions into the first one's id. */
export function mergeCaptions(first, second) {
  const text = [first.text.trim(), second.text.trim()].filter(Boolean).join(' ');
  const bothUnedited =
    first.original && second.original && !isEdited(first) && !isEdited(second);
  const words =
    first.words.length && second.words.length ? [...first.words, ...second.words] : [];
  const merged = {
    ...first,
    start: Math.min(first.start, second.start),
    end: Math.max(first.end, second.end),
    text,
    words: bothUnedited ? words : [],
    source: first.source === 'ai' && second.source === 'ai' ? 'ai' : 'manual',
    styling: mergeStyling(first.styling, tokenize(first.text).length, second.styling),
  };
  merged.original = bothUnedited ? snapshot(merged) : null;
  return merged;
}

/** 83.456 -> "1:23.45" (or "1:02:03.45" past an hour). */
export function formatTimestamp(seconds) {
  if (!Number.isFinite(seconds) || seconds < 0) return '0:00.00';
  const totalCentis = Math.round(seconds * 100);
  const centis = totalCentis % 100;
  const totalSeconds = Math.floor(totalCentis / 100);
  const s = totalSeconds % 60;
  const m = Math.floor(totalSeconds / 60) % 60;
  const h = Math.floor(totalSeconds / 3600);
  const pad = (n) => String(n).padStart(2, '0');
  return h > 0 ? `${h}:${pad(m)}:${pad(s)}.${pad(centis)}` : `${m}:${pad(s)}.${pad(centis)}`;
}

/** Parses "1:23.45", "83.45", "1:02:03.4" into seconds. Returns NaN if invalid. */
export function parseTimestamp(value) {
  const trimmed = String(value).trim();
  if (!/^\d+(:\d{1,2}){0,2}(\.\d+)?$/.test(trimmed)) return NaN;
  const parts = trimmed.split(':');
  const hasColon = parts.length > 1;
  const seconds = Number(parts.pop());
  const minutes = parts.length ? Number(parts.pop()) : 0;
  const hours = parts.length ? Number(parts.pop()) : 0;
  if (hasColon && seconds >= 60) return NaN;
  return round(hours * 3600 + minutes * 60 + seconds);
}
