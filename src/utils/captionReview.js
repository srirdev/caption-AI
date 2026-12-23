export function reviewWords(caption) {
  if (caption.source !== 'ai' || caption.text !== caption.original?.text) return [];
  return caption.words.filter((word) => word.probability == null || word.probability < 0.55);
}

export function needsAudioReview(caption) {
  return caption.source === 'ai' && caption.text === caption.original?.text &&
    (caption.inspectionFlag || reviewWords(caption).length > 0);
}

// Only offer a spelling when the edit maps unambiguously to one Tamil source word.
export function spellingEdit(caption) {
  const original = caption.original;
  if (caption.source !== 'ai' || !original || caption.text === original.text) return null;
  const words = original.words;
  if (!words.length || words.map((w) => w.text).join(' ') !== original.text) return null;
  const edited = caption.text.trim().split(/\s+/);
  if (edited.length < words.length) return null;
  let i = 0;
  while (i < words.length && words[i].text === edited[i]) i++;
  const word = words[i];
  if (!word || word.estimated || !word.original_text) return null;
  const end = i + 1 + edited.length - words.length;
  if (words.slice(i + 1).some((w, j) => w.text !== edited[end + j])) return null;
  const source = word.original_text.normalize('NFC').replace(/^[.,!?]+|[.,!?]+$/g, '');
  const replacement = edited.slice(i, end).join(' ').replace(/^[.,!?]+|[.,!?]+$/g, '');
  if (!/^[\u0b80-\u0bff]+$/.test(source) || !/^[a-z]+( [a-z]+)*$/i.test(replacement)) return null;
  if (replacement === word.text.replace(/^[.,!?]+|[.,!?]+$/g, '')) return null;
  return { source, replacement };
}

export function withSpelling(spellings, { source, replacement }) {
  const pairs = spellings.normalize('NFC').split(',').map((p) => p.trim()).filter(Boolean);
  if (pairs.some((p) => p.split('=')[0] === source)) {
    throw new Error('This word already has a spelling. Change it in Settings.');
  }
  const next = [...pairs, source + '=' + replacement].join(',');
  if (next.length > 500) throw new Error('Custom spellings are full. Remove unused entries in Settings.');
  return next;
}
