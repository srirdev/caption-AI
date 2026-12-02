import { useEffect, useRef } from 'react';
import { ChevronDown, Loader2, Plus, RefreshCw, Sparkles } from 'lucide-react';
import ErrorAlert from '../ErrorAlert';
import SuggestionCard from './SuggestionCard';
import { useCreative } from '../../context/CreativeContext';
import { TEXT_TYPES, TONES, WRITING_STYLES } from '../../data/creativeOptions';
import { formatTimestamp } from '../../utils/captionUtils';
import { LANGUAGES } from '../../utils/languages';

const ANALYSIS_STAGES = {
  uploading: 'Uploading video',
  queued: 'Waiting',
  detecting_scenes: 'Finding scenes',
  extracting_frames: 'Looking at the video',
  analyzing_frames: 'Understanding the video',
  summarizing: 'Almost done',
};

function SelectField({ label, value, options, onChange }) {
  return (
    <label className="block">
      <span className="mb-1 block text-xs text-zinc-400">{label}</span>
      <select
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="h-9 w-full cursor-pointer rounded-lg border border-white/10 bg-ink-800 px-2 text-xs text-zinc-100 outline-none focus:border-accent-400/60"
      >
        {options.map((o) => (
          <option key={o.id} value={o.id}>
            {o.label}
          </option>
        ))}
      </select>
    </label>
  );
}

function Collapsible({ title, children, defaultOpen = false }) {
  return (
    <details className="group border-t border-white/[0.06]" open={defaultOpen || undefined}>
      <summary className="flex cursor-pointer list-none items-center justify-between px-3.5 py-3 text-xs font-medium text-zinc-400 hover:text-zinc-200">
        {title}
        <ChevronDown className="size-3.5 transition-transform group-open:rotate-180" />
      </summary>
      <div className="px-3.5 pb-3.5">{children}</div>
    </details>
  );
}

/** Shown when no AI model is set up: one plain sentence, setup steps hidden under "Technical details". */
function NotAvailable({ status, onRetry }) {
  return (
    <div className="m-3.5 rounded-xl border border-white/[0.08] bg-white/[0.02] p-3.5">
      <p className="text-sm text-zinc-200">AI text ideas aren&apos;t available yet.</p>
      <p className="mt-1 text-xs text-zinc-500">You can still add your own text above.</p>
      <details className="mt-3 text-xs">
        <summary className="cursor-pointer text-zinc-500 hover:text-zinc-300">Technical details</summary>
        <div className="mt-2 space-y-2 text-[11px] leading-relaxed text-zinc-400">
          <p>{status.configured ? status.message : 'No vision-capable AI model is configured on the caption service.'}</p>
          {!status.configured && (
            <pre className="overflow-x-auto rounded-lg bg-black/40 p-2 text-[10px] text-zinc-300">
              {'CAPTIONCRAFT_AI_BASE_URL=http://127.0.0.1:11434/v1\nCAPTIONCRAFT_AI_VISION_MODEL=gemma3:4b'}
            </pre>
          )}
          <p>Any OpenAI-compatible server works (Ollama, LM Studio, llama.cpp). Set the variables and restart the backend.</p>
        </div>
      </details>
      <button type="button" onClick={onRetry} className="btn-secondary mt-3 px-3 py-1.5 text-xs">
        <RefreshCw className="size-3.5" />
        Check again
      </button>
    </div>
  );
}

/**
 * AI text ideas: understands the video, suggests creative text, and adds chosen ideas
 * to the video as text overlays (separate from speech captions).
 */
export default function CreativeTextPanel({ transcript, overlayTexts, onAddSuggestions, onSeek }) {
  const creative = useCreative();
  const { aiStatus, analysis, analysisJob, settings, suggestions, generation } = creative;
  const aiReady = Boolean(aiStatus.configured && aiStatus.reachable);
  const analyzing = analysisJob.status === 'running';
  const generating = generation.status === 'running';
  const busy = analyzing || generating;

  const run = (mode, target = null) => creative.generate({ transcript, existingTexts: overlayTexts, mode, target });

  // "Get text ideas" = analyze (if needed) then generate, as one step.
  const pendingRef = useRef(false);
  useEffect(() => {
    if (pendingRef.current && analysis?.ai_used && !analyzing) {
      pendingRef.current = false;
      run('replace');
    }
    if (analysisJob.status === 'error') pendingRef.current = false;
  }, [analysis, analyzing, analysisJob.status]); // eslint-disable-line react-hooks/exhaustive-deps

  const getIdeas = () => {
    const transcriptChanged = Boolean(analysis) && creative.analysisTranscriptCount !== transcript.length;
    if (analysis?.ai_used && !transcriptChanged) {
      run('replace');
    } else {
      pendingRef.current = true;
      creative.analyze({ transcript });
    }
  };

  const addSuggestions = (list) => {
    onAddSuggestions(list);
    list.forEach((s) => creative.updateSuggestion(s.id, { addedCount: (s.addedCount ?? 0) + 1 }));
  };

  if (aiStatus.loading) {
    return <p className="p-4 text-xs text-zinc-500">Checking…</p>;
  }
  if (!aiReady) {
    return <NotAvailable status={aiStatus} onRetry={creative.refreshAiStatus} />;
  }

  return (
    <div className="pb-2">
      <div className="p-3.5">
        <h2 className="flex items-center gap-1.5 text-sm font-semibold text-white">
          <Sparkles className="size-4 text-accent-300" />
          AI text ideas
        </h2>

        {busy ? (
          <div className="mt-3" role="status" aria-live="polite">
            <p className="flex items-center gap-2 text-xs text-zinc-300">
              <Loader2 className="size-3.5 animate-spin text-accent-300" />
              {analyzing ? (ANALYSIS_STAGES[analysisJob.stage] ?? 'Working') : 'Writing ideas…'}
            </p>
            {analyzing && (
              <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-white/[0.08]">
                <div
                  className="h-full rounded-full bg-linear-to-r from-accent-500 to-indigo-400 transition-[width] duration-300"
                  style={{ width: `${Math.max(4, Math.round((analysisJob.progress ?? 0) * 100))}%` }}
                />
              </div>
            )}
            <button
              type="button"
              onClick={analyzing ? creative.cancelAnalysis : creative.cancelGeneration}
              className="btn-secondary mt-2.5 w-full py-1.5 text-xs"
            >
              Cancel
            </button>
          </div>
        ) : (
          <button type="button" onClick={getIdeas} className="btn-primary mt-3 w-full py-2.5 text-sm">
            <Sparkles className="size-4" />
            {suggestions.length ? 'New ideas' : 'Get text ideas'}
          </button>
        )}

        {analysisJob.status === 'error' && <ErrorAlert message={analysisJob.error} className="mt-3" fallback="The video couldn't be analyzed. Please try again." />}
        {generation.status === 'error' && <ErrorAlert message={generation.error} className="mt-3" fallback="No ideas could be created. Please try again." />}
        {analysis && !analysis.ai_used && !busy && (
          <p className="mt-3 text-xs text-zinc-500">The AI couldn&apos;t describe this video, so no ideas were created.</p>
        )}
      </div>

      <Collapsible title="Idea options">
        <div className="grid grid-cols-2 gap-2">
          <SelectField label="Type" value={settings.textType} options={TEXT_TYPES} onChange={(textType) => creative.setSettings({ textType })} />
          <SelectField label="Style" value={settings.style} options={WRITING_STYLES} onChange={(style) => creative.setSettings({ style })} />
          <SelectField label="Tone" value={settings.tone} options={TONES} onChange={(tone) => creative.setSettings({ tone })} />
          <SelectField
            label="Language"
            value={settings.language}
            options={LANGUAGES.map((l) => ({ id: l.code, label: l.name }))}
            onChange={(language) => creative.setSettings({ language })}
          />
        </div>
        <div className="mt-2.5">
          <span className="mb-1 block text-xs text-zinc-400">How many</span>
          <div className="flex gap-1" role="radiogroup" aria-label="How many ideas">
            {[2, 4, 6, 8].map((n) => (
              <button
                key={n}
                type="button"
                role="radio"
                aria-checked={settings.count === n}
                onClick={() => creative.setSettings({ count: n })}
                className={`flex-1 cursor-pointer rounded-lg border py-1.5 text-xs transition-colors ${
                  settings.count === n ? 'border-accent-400/60 bg-accent-500/15 text-white' : 'border-white/[0.08] text-zinc-400 hover:text-zinc-200'
                }`}
              >
                {n}
              </button>
            ))}
          </div>
        </div>
        <label className="mt-2.5 block">
          <span className="mb-1 block text-xs text-zinc-400">Extra instructions (optional)</span>
          <textarea
            value={settings.instructions}
            onChange={(e) => creative.setSettings({ instructions: e.target.value })}
            rows={2}
            maxLength={500}
            placeholder="e.g. Short and catchy, simple English"
            className="w-full resize-none rounded-lg border border-white/10 bg-ink-800 px-2.5 py-2 text-xs text-zinc-100 outline-none placeholder:text-zinc-600 focus:border-accent-400/60"
          />
        </label>
      </Collapsible>

      {suggestions.length > 0 && (
        <div className="border-t border-white/[0.06] p-3.5">
          <div className="mb-2.5 flex items-center justify-between">
            <p className="text-xs font-medium text-zinc-300">Ideas ({suggestions.length})</p>
            <div className="flex gap-1">
              <button type="button" onClick={() => run('more')} disabled={generating} className="btn-secondary px-2 py-1 text-[11px]">
                <Plus className="size-3" />
                More
              </button>
              <button type="button" onClick={() => addSuggestions(suggestions)} className="btn-secondary px-2 py-1 text-[11px]">
                Add all
              </button>
            </div>
          </div>
          <ul className="space-y-2.5">
            {suggestions.map((s) => (
              <SuggestionCard
                key={s.id}
                suggestion={s}
                regenerating={generating && generation.targetId === s.id}
                busy={generating}
                onAdd={(suggestion) => addSuggestions([suggestion])}
                onSave={(id, text) => creative.updateSuggestion(id, { text })}
                onRegenerate={(suggestion) => run('regenerate', suggestion)}
                onDelete={creative.removeSuggestion}
                onSeek={onSeek}
              />
            ))}
          </ul>
        </div>
      )}

      {analysis?.ai_used && (
        <Collapsible title="About this video">
          {analysis.summary && <p className="text-xs leading-relaxed text-zinc-300">{analysis.summary}</p>}
          <ul className="mt-2 space-y-1">
            {analysis.scenes.map((scene, i) => (
              <li key={scene.id}>
                <button
                  type="button"
                  onClick={() => onSeek(scene.start)}
                  className="flex w-full cursor-pointer gap-2 rounded-lg p-1 text-left hover:bg-white/[0.04]"
                >
                  {scene.thumbnail ? (
                    <img src={scene.thumbnail} alt="" className="h-9 w-14 shrink-0 rounded-md object-cover" />
                  ) : (
                    <span className="h-9 w-14 shrink-0 rounded-md bg-white/5" />
                  )}
                  <span className="min-w-0">
                    <span className="block font-mono text-[10px] text-zinc-500 tabular-nums">
                      Scene {i + 1} · {formatTimestamp(scene.start)}
                    </span>
                    <span className="line-clamp-2 text-[11px] leading-snug text-zinc-300">{scene.title ?? scene.description ?? ''}</span>
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </Collapsible>
      )}
    </div>
  );
}
