import { useEffect, useState } from 'react';
import { Segmented, Switch } from '../styling/controls';
import { getTranscriptionOptions } from '../../services/transcriptionApi';

export const DEFAULT_ACCURACY = {
  model: 'auto',
  profile: 'high',
  conversational: true,
  reviewed: true,
  correction: false,
  inspector: true,
  separateMusic: true,
  spellings: '',
  vad: true,
  wordTimestamps: true,
  enhance: true,
  keywords: '',
};

const MODEL_HINTS = {
  small: 'Quickest, least accurate for Tamil',
  medium: 'Good for Tamil, slower',
  'large-v3-turbo': 'Fast decoding for reels',
  'large-v3': 'Wider search and targeted mixed-speech retries',
};
const MODEL_SIZES = { small: '0.5 GB', medium: '1.5 GB', 'large-v3-turbo': '1.6 GB', 'large-v3': '3.1 GB' };

const STORAGE_KEY = 'captioncraft.accuracy.v1';

/** Saved transcription settings (only the keys this version knows). */
export function loadAccuracy() {
  try {
    const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) || '{}');
    return Object.fromEntries(Object.entries(DEFAULT_ACCURACY).map(([key, value]) => [key, saved[key] ?? value]));
  } catch {
    return DEFAULT_ACCURACY;
  }
}

export function saveAccuracy(next) {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
}

/** Loads which Whisper models the server can offer. */
export function useEngineOptions() {
  const [options, setOptions] = useState(null);
  useEffect(() => {
    const controller = new AbortController();
    getTranscriptionOptions(controller.signal).then(setOptions).catch(() => setOptions(null));
    return () => controller.abort();
  }, []);
  return options;
}

function Row({ label, hint, children }) {
  return (
    <div className="grid gap-2 py-4 sm:grid-cols-[200px_minmax(0,1fr)] sm:items-center sm:gap-6">
      <div>
        <p className="text-sm text-zinc-200">{label}</p>
        {hint && <p className="mt-0.5 text-xs text-zinc-500">{hint}</p>}
      </div>
      <div>{children}</div>
    </div>
  );
}

/** Transcription settings (Settings page). Only lists options the backend implements. */
export default function AccuracySettings({ value, onChange, engines }) {
  const set = (patch) => onChange({ ...value, ...patch });
  const preset = { fast: 'large-v3-turbo', high: 'large-v3' }[value.profile];
  const model = preset || (value.model === 'auto' ? engines?.auto_model : value.model);
  const missing = engines && !engines.downloaded?.[model];
  const limited = engines && (engines.free_ram_gb < 6 || (engines.vram_mb != null && engines.vram_mb < 5120));

  return (
    <div className="divide-y divide-white/[0.06]">
      <Row
        label="Accuracy profile"
        hint={value.profile === 'high' ? 'Compares 1x, 0.75x and 0.5x for Tamil + English. Allow extra time on CPU.' : MODEL_HINTS[model]}
      >
        <Segmented
          label="Accuracy"
          value={value.profile}
          onChange={(profile) => set({ profile, model: 'auto' })}
          options={[
            { value: 'auto', label: 'Auto' },
            { value: 'fast', label: 'Fast' },
            { value: 'high', label: 'High Accuracy' },
          ]}
        />
      </Row>
      <Row label="Whisper model" hint={engines ? `${model} · ${engines.device?.toUpperCase() ?? 'Auto'} · ${missing ? `${MODEL_SIZES[model]} download on first use` : 'Downloaded'}` : 'Waiting for service'}>
        {!preset && <select aria-label="Model preference" className="rounded-lg bg-ink-800 p-2 text-sm" value={value.model} onChange={(event) => set({ model: event.target.value })}>
          <option value="auto">Choose for this device</option>
          {Object.keys(MODEL_HINTS).map((name) => <option key={name}>{name}</option>)}
        </select>}
        {model === 'large-v3' && <p className="text-xs text-amber-300">{limited ? 'Limited free RAM or GPU memory. Loading may fail. ' : ''}Large v3 can be slow on CPU. No automatic downgrade for High Accuracy.</p>}
      </Row>
      <Row label="Word timing" hint="Needed for word-by-word highlight">
        <Switch label="Time every word" checked={value.wordTimestamps} onChange={(wordTimestamps) => set({ wordTimestamps })} />
      </Row>
      <Row label="Noise reduction" hint="Also levels quiet speech">
        <Switch label="Reduce noise and boost quiet speech" checked={value.enhance} onChange={(enhance) => set({ enhance })} />
      </Row>
      <Row label="Background music removal" hint={engines?.music_available ? 'Separate vocals with local Demucs' : 'Requires a configured Demucs environment'}>
        <Switch label="Remove music" checked={value.separateMusic} onChange={(separateMusic) => set({ separateMusic })} />
      </Row>
      <Row label="Conversational spelling" hint="Thanglish only · Na instead of Naan">
        <Switch label="Conversational spelling" checked={value.conversational} onChange={(conversational) => set({ conversational })} />
      </Row>
      <Row label="Reviewed openings" hint="Thanglish only · reuse locally verified lines for identical files. Turn off to see automatic captions.">
        <Switch label="Use reviewed openings" checked={value.reviewed} onChange={(reviewed) => set({ reviewed })} />
      </Row>
      <Row label="Custom spellings" hint="Tamil=Roman pairs, separated by commas">
        <input aria-label="Custom spellings" className="w-full rounded-lg bg-ink-800 p-2 text-sm" placeholder="நான்=Na, எனக்கு=Enaku" maxLength={500} value={value.spellings} onChange={(event) => set({ spellings: event.target.value })} />
      </Row>
      <Row label="Qwen3 final inspection" hint={engines?.inspector_available === false ? 'Local Qwen3 model or runtime unavailable' : 'High Accuracy · checks Thanglish text locally and flags suspicious lines for audio review'}>
        <Switch label="Inspect final captions" checked={value.inspector} onChange={(inspector) => set({ inspector })} />
      </Row>
      <Row label="Local AI correction" hint="Thanglish only · requires a local text server">
        <Switch label="Correct spelling locally" checked={value.correction} onChange={(correction) => set({ correction })} />
      </Row>
      <Row label="Skip silence" hint="Avoids text appearing during music">
        <Switch label="Ignore silent and music-only parts" checked={value.vad} onChange={(vad) => set({ vad })} />
      </Row>
      <Row label="Custom vocabulary" hint="Separate names and phrases with commas. High Accuracy adds an English pass to check English names in Thanglish.">
        <textarea
          value={value.keywords}
          onChange={(e) => set({ keywords: e.target.value })}
          rows={2}
          maxLength={200}
          aria-label="Custom words"
          placeholder="e.g. Doomsday, Marvel, Avengers, Endgame"
          className="w-full resize-none rounded-lg border border-white/10 bg-ink-800 px-2.5 py-2 text-xs text-zinc-100 outline-none placeholder:text-zinc-600 focus:border-accent-400/60"
        />
      </Row>
    </div>
  );
}
