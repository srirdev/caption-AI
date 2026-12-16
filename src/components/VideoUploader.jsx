import { CloudUpload, FolderOpen } from 'lucide-react';
import ErrorAlert from './ErrorAlert';
import UploadProgress from './UploadProgress';
import { MAX_FILE_SIZE, SUPPORTED_FORMATS, formatFileSize } from '../utils/videoUtils';

/** Drag-and-drop area for choosing a video. */
export default function VideoUploader({ upload }) {
  const { error, progress, isDragging, isProcessing, dragHandlers, openFilePicker, cancel, dismissError } = upload;

  return (
    <section aria-labelledby="upload-title">
      <h1 id="upload-title" className="text-center text-3xl font-semibold tracking-tight text-balance text-white sm:text-4xl">
        Create captions for video or audio
      </h1>

      <div
        {...dragHandlers}
        data-testid="dropzone"
        onClick={(event) => {
          // Only open the picker for clicks on the empty area, not on inner buttons.
          if (!isProcessing && event.target === event.currentTarget) openFilePicker();
        }}
        className={`mt-8 flex min-h-[340px] flex-col items-center justify-center rounded-3xl border-2 border-dashed px-5 py-12 text-center transition-colors duration-200 sm:min-h-[380px] ${
          isDragging
            ? 'border-accent-400/70 bg-accent-500/[0.08]'
            : 'border-white/[0.12] bg-ink-850/50 hover:border-white/25'
        } ${isProcessing ? '' : 'cursor-pointer'}`}
      >
        {isProcessing ? (
          <div className="w-full">
            <UploadProgress
              file={progress.file}
              percent={progress.percent}
              stage={progress.stage}
              previewUrl={progress.previewUrl}
              onCancel={cancel}
            />
          </div>
        ) : (
          <div className="pointer-events-none flex flex-col items-center">
            <span className="flex size-16 items-center justify-center rounded-2xl bg-accent-500/15">
              <CloudUpload className="size-8 text-accent-300" strokeWidth={1.7} />
            </span>
            <p className="mt-5 text-base font-medium text-zinc-100">
              {isDragging ? 'Drop your file here' : 'Drag and drop video or audio here'}
            </p>
            <button type="button" onClick={openFilePicker} className="btn-primary pointer-events-auto mt-5 px-6 py-3">
              <FolderOpen className="size-4" />
              Browse files
            </button>
            <p className="mt-6 text-xs text-zinc-500">
              {SUPPORTED_FORMATS.map((f) => f.label).join(', ')} · up to {formatFileSize(MAX_FILE_SIZE)}
            </p>
          </div>
        )}

        {error && !isProcessing && (
          <div className="mt-6 w-full max-w-md">
            <ErrorAlert message={error} onDismiss={dismissError} fallback="This video couldn't be opened. Try another file." />
          </div>
        )}
      </div>
    </section>
  );
}
