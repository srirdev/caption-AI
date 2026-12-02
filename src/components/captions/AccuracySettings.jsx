import { useEffect, useState } from 'react';
import { Segmented, Switch } from '../styling/controls';
import { getTranscriptionOptions } from '../../services/transcriptionApi';

export const DEFAULT_ACCURACY = {
  model: 'auto',
  vad: true,
  wordTimestamps: true,
  enhance: false,
};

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
  const mediumMissing = engines && !engines.downloaded?.medium;

  return (
    <div className="divide-y divide-white/[0.06]">
      <Row
        label="Accuracy"
        hint={
          value.model === 'medium'
            ? `Best for Tamil, 2–4× slower${mediumMissing ? ' · 1.5 GB download on first use' : ''}`
            : 'Fast'
        }
      >
        <Segmented
          label="Accuracy"
          value={value.model === 'medium' ? 'medium' : 'auto'}
          onChange={(model) => set({ model })}
          options={[
            { value: 'auto', label: 'Fast' },
            { value: 'medium', label: 'Best' },
          ]}
        />
      </Row>
      <Row label="Word timing" hint="Needed for word-by-word highlight">
        <Switch label="Time every word" checked={value.wordTimestamps} onChange={(wordTimestamps) => set({ wordTimestamps })} />
      </Row>
      <Row label="Clean up audio" hint="Helps with quiet or noisy recordings">
        <Switch label="Reduce noise and boost quiet speech" checked={value.enhance} onChange={(enhance) => set({ enhance })} />
      </Row>
      <Row label="Skip silence" hint="Avoids text appearing during music">
        <Switch label="Ignore silent and music-only parts" checked={value.vad} onChange={(vad) => set({ vad })} />
      </Row>
    </div>
  );
}
