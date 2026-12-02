// Mirrors backend/app/languages.py. `lang` is used for correct font shaping.
export const LANGUAGES = [
  { code: 'en', name: 'English', native: 'English' },
  { code: 'ta', name: 'Tamil', native: 'தமிழ்' },
  { code: 'hi', name: 'Hindi', native: 'हिन्दी' },
  { code: 'ml', name: 'Malayalam', native: 'മലയാളം' },
  { code: 'te', name: 'Telugu', native: 'తెలుగు' },
  { code: 'kn', name: 'Kannada', native: 'ಕನ್ನಡ' },
];

export const AUTO_LANGUAGE = 'auto';
// Code-switched Tamil + English: no single language is forced (per-segment detection).
export const MIXED_LANGUAGE = 'mixed';

export function getLanguage(code) {
  return LANGUAGES.find((language) => language.code === code) ?? null;
}
