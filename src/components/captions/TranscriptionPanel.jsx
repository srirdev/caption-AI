import { Check, Loader2, RotateCcw, Sparkles, X } from 'lucide-react';
import ErrorAlert from '../ErrorAlert';
import LanguageSelect from './LanguageSelect';
import { STAGES } from '../../hooks/useTranscription';

function StageList({ stage, progress, detail }) {
  const currentIndex = STAGES.findIndex((s) => s.id === stage);

  return (
    <ol className="space-y-1" aria-label="Caption generation progress">
      {STAGES.map((item, index) => {
        const done = index < currentIndex || stage === 'completed';
        const active = index === currentIndex && stage !== 'completed';
        const showPercent = active && (item.id === 'preparing' || item.id === 'transcribing');

        return (
          <li
            key={item.id}
            aria-current={active ? 'step' : undefined}
            className={`flex items-center gap-3 rounded-xl px-3 py-2.5 transition-colors duration-300 ${active ? 'bg-white/[0.05]' : ''}`}
          >
            <span
              className={`flex size-6 shrink-0 items-center justify-center rounded-full border ${
                done
                  ? 'border-emerald-400/40 bg-emerald-400/15 text-emerald-300'
                  : active
                    ? 'border-accent-400/50 bg-accent-500/15 text-accent-300'
                    : 'border-white/10 text-zinc-600'
              }`}
            >
              {done ? (
                <Check className="size-3.5" />
              ) : active ? (
                <Loader2 className="size-3.5 animate-spin" />
              ) : (
                <span className="text-[10px] font-semibold">{index + 1}</span>
              )}
            </span>
            <div className="min-w-0 flex-1">
              <p className={`text-sm ${done || active ? 'text-zinc-100' : 'text-zinc-500'}`}>{item.label}</p>
              {active && detail && <p className="mt-0.5 text-xs text-zinc-500">{detail}</p>}
              {showPercent && (
                <div className="mt-2 h-1 overflow-hidden rounded-full bg-white/[0.08]">
                  <div
                    className="h-full rounded-full bg-linear-to-r from-accent-500 to-indigo-400 transition-[width] duration-500 ease-out"
                    style={{ width: `${Math.max(3, Math.round(progress * 100))}%` }}
                  />
                </div>
              )}
            </div>
            {showPercent && <span className="text-xs text-zinc-500 tabular-nums">{Math.round(progress * 100)}%</span>}
          </li>
        );
      })}
    </ol>
  );
}

/** Language choice, "Generate captions" and live progress. */
export default function TranscriptionPanel({ transcription, language, onLanguageChange, onGenerate, service, onBack }) {
  const { status, stage, detail, progress, error, cancel } = transcription;
  const running = status === 'running';
  const serviceReady = service.status === 'ready';

  return (
    <div className="flex h-full flex-col p-4 sm:p-5">
      <h2 className="text-base font-semibold text-white">{running ? 'Creating captions…' : 'Generate captions'}</h2>

      {running ? (
        <div className="mt-4">
          <StageList stage={stage} progress={progress} detail={detail} />
          <button type="button" onClick={cancel} className="btn-secondary mt-4">
            <X className="size-4" />
            Cancel
          </button>
        </div>
      ) : (
        <div className="mt-4 space-y-4">
          <div>
            <label htmlFor="caption-language" className="mb-1.5 block text-xs font-medium text-zinc-400">
              Spoken language
            </label>
            <LanguageSelect value={language} onChange={onLanguageChange} />
          </div>

          {error && <ErrorAlert message={error} fallback="Captions couldn't be created. Please try again." />}
          {service.status === 'offline' && (
            <ErrorAlert message={service.message} fallback="The caption service isn't running. Start it and try again." />
          )}
          {service.status === 'loading' && (
            <p className="flex items-center gap-2 rounded-xl bg-white/[0.04] px-3 py-2.5 text-xs text-zinc-400">
              <Loader2 className="size-3.5 animate-spin" />
              Getting ready…
            </p>
          )}

          <div className="flex flex-wrap gap-2">
            <button type="button" onClick={onGenerate} disabled={!serviceReady} className="btn-primary flex-1 py-3">
              {error ? <RotateCcw className="size-4" /> : <Sparkles className="size-4" />}
              {error ? 'Try again' : 'Generate captions'}
            </button>
            {service.status === 'offline' && (
              <button type="button" onClick={service.retry} className="btn-secondary">
                Check again
              </button>
            )}
            {onBack && (
              <button type="button" onClick={onBack} className="btn-secondary">
                Cancel
              </button>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
