import { useState } from 'react';
import Header from '../components/Header';
import AccuracySettings, { loadAccuracy, saveAccuracy, useEngineOptions } from '../components/captions/AccuracySettings';

/** App settings: advanced transcription options. */
export default function Settings() {
  const [accuracy, setAccuracy] = useState(loadAccuracy);
  const engines = useEngineOptions();
  const update = (next) => {
    setAccuracy(next);
    saveAccuracy(next);
  };

  return (
    <>
      <Header active="settings" />
      <main className="mx-auto max-w-3xl px-4 pt-10 pb-16 sm:px-6">
        <h1 className="text-2xl font-semibold tracking-tight text-white">Settings</h1>

        <section className="glass-panel mt-6 px-5 py-2 sm:px-6" aria-labelledby="transcription-settings">
          <h2 id="transcription-settings" className="pt-4 text-base font-semibold text-white">
            Transcription
          </h2>
          <AccuracySettings value={accuracy} onChange={update} engines={engines} />
        </section>
        <p className="mt-2 px-1 text-xs text-zinc-500">Saved automatically. Used the next time you generate captions.</p>
      </main>
    </>
  );
}
