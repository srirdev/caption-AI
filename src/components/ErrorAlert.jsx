import { CircleAlert, X } from 'lucide-react';

// Messages that read like logs or configuration hints are moved into "Technical details".
const TECHNICAL = /[A-Z][A-Z0-9]*_[A-Z0-9_]+|\.env\b|backend|HTTP|\(\d{3}\)|Traceback|Failed to fetch|NetworkError|ECONN|stack|exception/i;

export function isTechnical(message) {
  return TECHNICAL.test(message ?? '');
}

/**
 * Error message with an optional, collapsed "Technical details" section.
 * `fallback` replaces a technical `message` with a plain sentence.
 */
export default function ErrorAlert({ message, details, fallback = 'Something went wrong. Please try again.', onDismiss, className = '' }) {
  if (!message) return null;
  const technical = !details && isTechnical(message);
  const text = technical ? fallback : message;
  const extra = details ?? (technical ? message : null);

  return (
    <div
      role="alert"
      className={`animate-fade-in flex items-start gap-3 rounded-xl border border-red-500/25 bg-red-500/[0.08] px-3.5 py-3 text-left ${className}`}
    >
      <CircleAlert className="mt-0.5 size-4 shrink-0 text-red-400" />
      <div className="min-w-0 flex-1">
        <p className="text-sm leading-relaxed text-red-200">{text}</p>
        {extra && (
          <details className="mt-1.5 text-xs">
            <summary className="cursor-pointer text-red-200/60 hover:text-red-200">Technical details</summary>
            <p className="mt-1 break-words font-mono text-[11px] leading-relaxed text-red-100/70">{extra}</p>
          </details>
        )}
      </div>
      {onDismiss && (
        <button
          type="button"
          onClick={onDismiss}
          className="-m-1 cursor-pointer rounded-lg p-1 text-red-300/70 transition-colors hover:bg-red-500/10 hover:text-red-200"
          aria-label="Dismiss"
        >
          <X className="size-4" />
        </button>
      )}
    </div>
  );
}
