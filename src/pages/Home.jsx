import { useEffect, useRef } from 'react';
import { ArrowRight, Film, X } from 'lucide-react';
import Header from '../components/Header';
import VideoUploader from '../components/VideoUploader';
import { useVideo } from '../context/VideoContext';
import { useVideoUpload } from '../hooks/useVideoUpload';
import { ACCEPT_ATTRIBUTE, formatDuration } from '../utils/videoUtils';

export default function Home({ navigate }) {
  const { video, clearVideo } = useVideo();
  const upload = useVideoUpload();

  // A newly added video goes straight into the editor.
  const initialVideoRef = useRef(video);
  useEffect(() => {
    if (video && video !== initialVideoRef.current) navigate('/editor');
  }, [video, navigate]);

  return (
    <>
      <Header active="home" />

      <input
        ref={upload.inputRef}
        type="file"
        accept={ACCEPT_ATTRIBUTE}
        onChange={upload.handleInputChange}
        className="hidden"
        aria-hidden="true"
        tabIndex={-1}
      />

      <main className="mx-auto max-w-3xl px-4 pt-10 pb-16 sm:px-6 sm:pt-16">
        {video && !upload.isProcessing && (
          <div className="glass-panel animate-fade-in mb-6 flex items-center gap-3 rounded-2xl p-3 pl-4">
            <Film className="size-5 shrink-0 text-accent-300" />
            <div className="min-w-0 flex-1">
              <p className="truncate text-sm font-medium text-white" title={video.name}>
                {video.name}
              </p>
              <p className="text-xs text-zinc-500">{formatDuration(video.duration)}</p>
            </div>
            <button type="button" onClick={() => navigate('/editor')} className="btn-primary py-2">
              Continue editing
              <ArrowRight className="size-4" />
            </button>
            <button type="button" onClick={() => window.confirm('Remove this video? Your captions and edits will be lost.') && clearVideo()}
              className="icon-btn" aria-label="Remove video" title="Remove video">
              <X className="size-4" />
            </button>
          </div>
        )}

        <VideoUploader upload={upload} />
      </main>
    </>
  );
}
