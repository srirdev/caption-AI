/**
 * Tamil script -> "Tanglish" romanization (approximate, rule-based).
 *
 * This is a DISPLAY conversion, not a transcription improvement: it only
 * changes how already-recognized Tamil words are written. Latin-script
 * (English) words pass through unchanged. It follows common informal
 * Tanglish spelling, including simple voicing rules (e.g. intervocalic க -> g,
 * த -> dh, ப -> b), so the output is readable but not a formal transliteration.
 */

const VOWELS = { 'அ': 'a', 'ஆ': 'aa', 'இ': 'i', 'ஈ': 'ee', 'உ': 'u', 'ஊ': 'oo', 'எ': 'e', 'ஏ': 'ae', 'ஐ': 'ai', 'ஒ': 'o', 'ஓ': 'oa', 'ஔ': 'au', 'ஃ': 'h' };
const SIGNS = { 'ா': 'aa', 'ி': 'i', 'ீ': 'ee', 'ு': 'u', 'ூ': 'oo', 'ெ': 'e', 'ே': 'ae', 'ை': 'ai', 'ொ': 'o', 'ோ': 'oa', 'ௌ': 'au' };
const PULLI = '்';
// [word-initial / default, intervocalic, doubled (after the same consonant + pulli)]
const CONSONANTS = {
  'க': ['k', 'g', 'k'], 'ங': ['ng', 'ng', 'ng'], 'ச': ['s', 's', 'ch'], 'ஞ': ['nj', 'nj', 'nj'],
  'ட': ['t', 'd', 't'], 'ண': ['n', 'n', 'n'], 'த': ['th', 'dh', 'th'], 'ந': ['n', 'n', 'n'],
  'ப': ['p', 'b', 'p'], 'ம': ['m', 'm', 'm'], 'ய': ['y', 'y', 'y'], 'ர': ['r', 'r', 'r'],
  'ல': ['l', 'l', 'l'], 'வ': ['v', 'v', 'v'], 'ழ': ['zh', 'zh', 'zh'], 'ள': ['l', 'l', 'l'],
  'ற': ['r', 'r', 't'], 'ன': ['n', 'n', 'n'], 'ஜ': ['j', 'j', 'j'], 'ஷ': ['sh', 'sh', 'sh'],
  'ஸ': ['s', 's', 's'], 'ஹ': ['h', 'h', 'h'], 'ஶ': ['sh', 'sh', 'sh'],
};
// After a nasal + pulli the next stop is voiced: ங்க -> ng, ஞ்ச -> nj, ந்த -> ndh, ம்ப -> mb.
const AFTER_NASAL = { 'க': 'g', 'ச': 'j', 'த': 'dh', 'ப': 'b', 'ட': 'd' };
const NASALS = new Set(['ங', 'ஞ', 'ந', 'ம', 'ண', 'ன']);

const TAMIL_RE = /[஀-௿]/;

export const hasTamil = (text) => TAMIL_RE.test(text || '');

export function romanizeTamil(text) {
  const chars = [...(text || '')];
  let out = '';
  let prevVowel = false; // previous sound ended in a vowel (for intervocalic voicing)
  let prevConsonant = null; // consonant + pulli just before this one
  for (let i = 0; i < chars.length; i += 1) {
    const ch = chars[i];
    if (VOWELS[ch]) {
      out += VOWELS[ch];
      prevVowel = ch !== 'ஃ';
      prevConsonant = null;
      continue;
    }
    const forms = CONSONANTS[ch];
    if (!forms) {
      if (ch === '‌' || ch === '‍') continue;
      out += ch;
      prevVowel = /[aeiou]/i.test(ch);
      prevConsonant = null;
      continue;
    }
    const next = chars[i + 1];
    const afterPulli = chars[i + 2];
    const wordFinal = next === PULLI && (afterPulli === undefined || !CONSONANTS[afterPulli]);
    let sound;
    if (next === PULLI && afterPulli === ch) sound = forms[2]; // first half of a doubled consonant: க்க -> kk
    else if (prevConsonant === ch) sound = forms[2];
    else if (ch === 'ங' && next === PULLI && afterPulli === 'க') sound = 'n'; // ங்க -> "ng"
    else if (prevConsonant && NASALS.has(prevConsonant) && AFTER_NASAL[ch]) sound = AFTER_NASAL[ch];
    else if (wordFinal) sound = forms[0]; // no voicing at the end of a word: பண்ணப் -> pannap
    else if (prevVowel && out.length > 0) sound = forms[1];
    else sound = forms[0];
    if (next === PULLI) {
      out += sound;
      i += 1;
      prevVowel = false;
      prevConsonant = ch;
    } else if (SIGNS[next]) {
      out += sound + SIGNS[next];
      i += 1;
      prevVowel = true;
      prevConsonant = null;
    } else {
      out += `${sound}a`;
      prevVowel = true;
      prevConsonant = null;
    }
  }
  return out;
}

/** Romanizes each whitespace token separately (keeps the token count, so word timings stay aligned). */
export function romanizeText(text) {
  return (text || '').split(/(\s+)/).map((part) => (hasTamil(part) ? romanizeTamil(part) : part)).join('');
}
