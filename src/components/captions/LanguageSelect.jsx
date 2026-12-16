import { ChevronDown, Languages } from 'lucide-react';
import { AUTO_LANGUAGE, LANGUAGES, MIXED_LANGUAGE, MIXED_LATIN_LANGUAGE } from '../../utils/languages';

// Most-used choices first; the other supported languages follow.
const PRIMARY = ['ta', 'en'];

export default function LanguageSelect({ value, onChange, disabled, id = 'caption-language', compact = false }) {
  const primary = PRIMARY.map((code) => LANGUAGES.find((l) => l.code === code));
  const others = LANGUAGES.filter((l) => !PRIMARY.includes(l.code));
  const label = (language) => (language.native === language.name ? language.name : `${language.name} · ${language.native}`);

  return (
    <div className="relative">
      <Languages className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-zinc-500" />
      <select
        id={id}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        disabled={disabled}
        aria-label="Spoken language"
        className={`w-full cursor-pointer appearance-none rounded-xl border border-white/10 bg-ink-800 pr-9 pl-9 text-sm text-zinc-100 transition-colors outline-none hover:border-white/20 focus-visible:border-accent-400/60 disabled:cursor-not-allowed disabled:opacity-50 ${
          compact ? 'py-2' : 'py-2.5'
        }`}
      >
        <option value={AUTO_LANGUAGE}>Auto-detect</option>
        {primary.map((language) => (
          <option key={language.code} value={language.code}>
            {label(language)}
          </option>
        ))}
        <option value={MIXED_LATIN_LANGUAGE}>Thanglish · Romanized Tamil + English</option>
        <option value={MIXED_LANGUAGE}>Tamil + English · Mixed script</option>
        <optgroup label="Other languages">
          {others.map((language) => (
            <option key={language.code} value={language.code}>
              {label(language)}
            </option>
          ))}
        </optgroup>
      </select>
      <ChevronDown className="pointer-events-none absolute top-1/2 right-3 size-4 -translate-y-1/2 text-zinc-500" />
    </div>
  );
}
