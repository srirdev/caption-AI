import { useEffect, useMemo, useRef, useState } from 'react';
import { Check, ChevronDown, Download, LoaderCircle, RotateCcw, TriangleAlert, X } from 'lucide-react';
import ErrorAlert from '../ErrorAlert';
import { Segmented } from '../styling/controls';
import { RENDER_STAGES, useRenderJob } from '../../hooks/useRenderJob';
import { renderDownloadUrl } from '../../services/renderApi';
import {
  ASPECTS,
  DEFAULT_EXPORT_SETTINGS,
  FIT_MODES,
  FRAME_RATES,
  MIN_SOURCE_FPS_FOR_60,
  QUALITIES,
  RESOLUTIONS,
  isUpscaled,
  outputSize,
} from '../../utils/exportOptions';
import { estimateFrameRate } from '../../utils/frameRate';
import { buildRenderSpec } from '../../utils/renderSpec';
import { formatDuration, formatFileSize } from '../../utils/videoUtils';

function Field({ label, hint, children }) {
  return (
    <div>
      <div className="mb-1.5 flex items-baseline justify-between gap-2">
        <p className="text-xs font-medium text-zinc-300">{label}</p>
        {hint && <p className="text-[11px] text-zinc-500">{hint}</p>}
      </div>
      {children}
    </div>
  );
}

function StageList({ stage, progress }) {
  const activeIndex = RENDER_STAGES.findIndex((s) => s.id === stage);
  const done = stage === 'completed';
  return (
    <ol className="space-y-2.5">
      {RENDER_STAGES.map((s, i) => {
        const state = done || i < activeIndex ? 'done' : i === activeIndex ? 'active' : 'pending';
        return (
          <li key={s.id} className="flex items-center gap-3">
            <span
              className={`flex size-5 shrink-0 items-center justify-center rounded-full border ${
                state === 'done'
                  ? 'border-emerald-400/50 bg-emerald-500/15 text-emerald-300'
                  : state === 'active'
                    ? 'border-accent-400/60 bg-accent-500/15 text-accent-300'
                    : 'border-white/10 text-zinc-600'
              }`}
            >
              {state === 'done' ? (
                <Check className="size-3" />
              ) : state === 'active' ? (
                <LoaderCircle className="size-3 animate-spin" />
              ) : (
                <span className="size-1 rounded-full bg-current" />
              )}
            </span>
            <p className={`flex-1 text-sm ${state === 'pending' ? 'text-zinc-500' : 'text-zinc-100'}`}>{s.label}</p>
            {state === 'active' && progress !== null && (
              <span className="font-mono text-xs text-zinc-300 tabular-nums">{Math.floor(progress * 100)}%</span>
            )}
          </li>
        );
      })}
    </ol>
  );
}

/** Remaining time, only once encoding has made measurable progress. */
function useEncodingEta(stage, progress, startedAt) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    if (stage !== 'encoding_video') return undefined;
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [stage]);
  if (stage !== 'encoding_video' || !startedAt || !progress || progress < 0.1) return null;
  const elapsed = (now - startedAt) / 1000;
  if (elapsed < 3) return null;
  return Math.max(0, Math.round((elapsed / progress) * (1 - progress)));
}

/**
 * Export flow: settings → progress → finished video (preview + download).
 * The video and project are sent to the backend only when Export is clicked.
 */
export default function ExportDialog({ open, onClose, video, captions, overlays, globalStyle, lang }) {
  const [settings, setSettings] = useState(DEFAULT_EXPORT_SETTINGS);
  const [sourceFps, setSourceFps] = useState(undefined); // undefined = measuring, null = unknown
  const render = useRenderJob();
  const dialogRef = useRef(null);

  const source = { width: video.width, height: video.height };
  const output = outputSize(video.width, video.height, settings.resolution, settings.aspect);
  const changesAspect = Math.abs(output.width / output.height - video.width / video.height) > 0.01;
  const upscaled = isUpscaled(source, output);
  const allows60 = sourceFps != null && sourceFps >= MIN_SOURCE_FPS_FOR_60;
  const textCount = useMemo(() => captions.filter((c) => c.text.trim()).length, [captions]);
  const eta = useEncodingEta(render.stage, render.progress, render.encodeStartedAt);

  useEffect(() => {
    if (!open || sourceFps !== undefined) return;
    estimateFrameRate(video.url).then(setSourceFps);
  }, [open, sourceFps, video.url]);

  // Escape closes the settings screen (not a running export).
  useEffect(() => {
    if (!open) return undefined;
    dialogRef.current?.focus();
    const onKey = (e) => {
      if (e.key === 'Escape' && render.status !== 'running') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, onClose, render.status]);

  if (!open) return null;

  const set = (key) => (value) => setSettings((s) => ({ ...s, [key]: value }));
  const startExport = () =>
    render.start({
      file: video.file,
      settings,
      buildSpec: () => buildRenderSpec({ captions, overlays, globalStyle, output, lang, duration: video.duration }),
    });
  const close = () => {
    if (render.status === 'running') return;
    render.discard(); // also deletes a finished file from the server
    onClose();
  };

  const done = render.status === 'completed' && render.result;
  const editing = render.status === 'idle' || render.status === 'error';
  const contents = [
    textCount ? `${textCount} caption${textCount === 1 ? '' : 's'}` : null,
    overlays.length ? `${overlays.length} text` : null,
  ].filter(Boolean);

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-sm" role="presentation">
      <div
        ref={dialogRef}
        tabIndex={-1}
        role="dialog"
        aria-modal="true"
        aria-labelledby="export-title"
        className={`glass-panel animate-page-in flex max-h-[92vh] w-full flex-col overflow-hidden bg-ink-900/95 outline-none ${done ? 'max-w-2xl' : 'max-w-md'}`}
      >
        <header className="flex items-center justify-between gap-3 border-b border-white/[0.06] px-5 py-4">
          <h2 id="export-title" className="text-base font-semibold text-white">
            {done ? 'Your video is ready' : render.status === 'running' ? 'Exporting…' : 'Export video'}
          </h2>
          {render.status !== 'running' && (
            <button type="button" onClick={close} className="icon-btn" aria-label="Close">
              <X className="size-4" />
            </button>
          )}
        </header>

        <div className="min-h-0 flex-1 overflow-y-auto px-5 py-5 [scrollbar-width:thin]">
          {editing && (
            <div className="space-y-4">
              <Field label="Resolution">
                <Segmented
                  label="Resolution"
                  value={settings.resolution}
                  onChange={set('resolution')}
                  options={RESOLUTIONS.map((r) => ({ value: r.id, label: r.label }))}
                />
              </Field>
              <Field label="Aspect ratio" hint={ASPECTS.find((a) => a.id === settings.aspect)?.hint}>
                <Segmented
                  label="Aspect ratio"
                  value={settings.aspect}
                  onChange={set('aspect')}
                  options={ASPECTS.map((a) => ({ value: a.id, label: a.label }))}
                />
              </Field>
              {changesAspect && (
                <Field label="Fit" hint={FIT_MODES.find((m) => m.id === settings.fit)?.detail}>
                  <Segmented
                    label="Fit"
                    size="sm"
                    value={settings.fit}
                    onChange={set('fit')}
                    options={FIT_MODES.map((m) => ({ value: m.id, label: m.label }))}
                  />
                </Field>
              )}
              <Field label="Quality" hint={QUALITIES.find((q) => q.id === settings.quality)?.detail}>
                <Segmented
                  label="Quality"
                  value={settings.quality}
                  onChange={set('quality')}
                  options={QUALITIES.map((q) => ({ value: q.id, label: q.label }))}
                />
              </Field>

              <details className="group rounded-xl border border-white/[0.06]">
                <summary className="flex cursor-pointer list-none items-center justify-between px-3.5 py-2.5 text-xs font-medium text-zinc-400 hover:text-zinc-200">
                  More options
                  <ChevronDown className="size-3.5 transition-transform group-open:rotate-180" />
                </summary>
                <div className="px-3.5 pb-3.5">
                  <Field label="Frame rate">
                    <Segmented
                      label="Frame rate"
                      size="sm"
                      value={settings.fps}
                      onChange={(v) => (v !== '60' || allows60) && set('fps')(v)}
                      options={FRAME_RATES.map((f) => ({
                        value: f.id,
                        label: f.label,
                        title: f.id === '60' && !allows60 ? 'Only for videos recorded at 50 fps or more' : f.label,
                        disabled: f.id === '60' && !allows60,
                      }))}
                    />
                  </Field>
                </div>
              </details>

              <p className="text-xs text-zinc-500">
                MP4 · {output.width}×{output.height}
                {contents.length ? ` · ${contents.join(', ')}` : ''}
              </p>
              {upscaled && (
                <p className="flex items-start gap-1.5 text-xs text-amber-300/90">
                  <TriangleAlert className="mt-px size-3.5 shrink-0" />
                  Larger than your video – it won&apos;t look sharper.
                </p>
              )}
              {render.status === 'error' && <ErrorAlert message={render.error} fallback="The export didn't finish. Please try again." />}
            </div>
          )}

          {render.status === 'running' && (
            <div aria-live="polite">
              <StageList stage={render.stage} progress={render.progress} />
              <div className="mt-5 h-1.5 overflow-hidden rounded-full bg-white/[0.08]">
                {render.progress !== null ? (
                  <div
                    className="h-full rounded-full bg-linear-to-r from-accent-500 to-indigo-400 transition-[width] duration-500"
                    style={{ width: `${Math.max(2, render.progress * 100)}%` }}
                  />
                ) : (
                  <div className="animate-shimmer h-full w-full bg-linear-to-r from-transparent via-accent-400/70 to-transparent" />
                )}
              </div>
              <p className="mt-2 text-xs text-zinc-500">
                {render.stage === 'encoding_video' && eta !== null
                  ? `About ${formatDuration(eta)} left`
                  : 'You can keep editing – changes made now won’t be in this export.'}
              </p>
            </div>
          )}

          {done && (
            <div className="space-y-4">
              <div className="flex items-center justify-center overflow-hidden rounded-xl bg-black ring-1 ring-white/[0.08]">
                <video
                  src={renderDownloadUrl(render.jobId, { inline: true })}
                  controls
                  playsInline
                  className="max-h-[50vh] w-full object-contain"
                  aria-label="Exported video preview"
                />
              </div>
              <a href={renderDownloadUrl(render.jobId)} download={render.result.file_name} className="btn-primary w-full py-3 text-[15px]">
                <Download className="size-4" />
                Download video
              </a>
              <p className="text-center text-xs text-zinc-500">
                {render.result.width}×{render.result.height} · {formatFileSize(render.result.size_bytes)} ·{' '}
                {formatDuration(render.result.duration)} · Available for 30 minutes
              </p>
            </div>
          )}
        </div>

        <footer className="flex items-center justify-end gap-2 border-t border-white/[0.06] px-5 py-4">
          {editing && (
            <>
              <button type="button" onClick={close} className="btn-secondary">
                Cancel
              </button>
              <button type="button" onClick={startExport} className="btn-primary" disabled={!video.file}>
                {render.status === 'error' ? <RotateCcw className="size-4" /> : <Download className="size-4" />}
                {render.status === 'error' ? 'Try again' : 'Export video'}
              </button>
            </>
          )}
          {render.status === 'running' && (
            <button type="button" onClick={render.cancel} className="btn-danger">
              <X className="size-4" /> Cancel export
            </button>
          )}
          {done && (
            <>
              <button type="button" onClick={render.discard} className="btn-secondary">
                Change settings
              </button>
              <button type="button" onClick={close} className="btn-secondary">
                Done
              </button>
            </>
          )}
        </footer>
      </div>
    </div>
  );
}
