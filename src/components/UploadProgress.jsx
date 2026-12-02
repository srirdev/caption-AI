import { X } from 'lucide-react';
import { formatFileSize } from '../utils/videoUtils';

/**
 * Shows progress while a video is read locally and its metadata is detected.
 * The file never leaves the device, so the copy avoids "uploading" language.
 */
export default function UploadProgress({ file, percent, stage, previewUrl, onCancel, compact = false }) {
  if (!file) return null;

  return (
    <div
      className={`animate-fade-in w-full ${compact ? '' : 'mx-auto max-w-md'}`}
      role="status"
      aria-live="polite"
    >
      <div className="flex items-center gap-4 rounded-2xl border border-white/[0.08] bg-white/[0.03] p-3.5">
        <div className="relative size-14 shrink-0 overflow-hidden rounded-xl bg-ink-700">
          {previewUrl && (
            <video
              src={previewUrl}
              muted
              playsInline
              preload="metadata"
              className="size-full object-cover opacity-80"
              aria-hidden="true"
            />
          )}
          <div className="absolute inset-0 overflow-hidden">
            <div className="animate-shimmer h-full w-full bg-linear-to-r from-transparent via-white/10 to-transparent" />
          </div>
        </div>

        <div className="min-w-0 flex-1">
          <p className="truncate text-sm font-medium text-zinc-100" title={file.name}>
            {file.name}
          </p>
          <p className="mt-0.5 text-xs text-zinc-500">{formatFileSize(file.size)}</p>

          <div
            className="mt-2.5 h-1.5 overflow-hidden rounded-full bg-white/[0.08]"
            role="progressbar"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={percent}
            aria-label="Opening video"
          >
            <div
              className="h-full rounded-full bg-linear-to-r from-accent-500 to-indigo-400 transition-[width] duration-300 ease-out"
              style={{ width: `${Math.max(percent, 3)}%` }}
            />
          </div>
          <div className="mt-1.5 flex items-center justify-between text-[11px] text-zinc-500">
            <span>{stage}…</span>
            <span className="tabular-nums">{percent}%</span>
          </div>
        </div>

        {onCancel && (
          <button type="button" onClick={onCancel} className="icon-btn shrink-0" aria-label="Cancel">
            <X className="size-4" />
          </button>
        )}
      </div>

    </div>
  );
}
