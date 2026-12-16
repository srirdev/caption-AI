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
export const MIXED_LANGUAGE = 'mixed';
// Same speech written fully in English letters (Tamil romanized, English spelled normally).
export const MIXED_LATIN_LANGUAGE = 'mixed-latin';

export function getLanguage(code) {
  return LANGUAGES.find((language) => language.code === code) ?? null;
}
