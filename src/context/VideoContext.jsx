import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';

const VideoContext = createContext(null);

/**
 * Holds the currently selected video so it survives navigation between pages.
 * The context owns the object URL: it revokes the previous URL whenever the
 * video is replaced or removed, and on unmount.
 *
 * video shape: { file, url, name, size, type, format, duration, width, height, addedAt }
 */
export function VideoProvider({ children }) {
  const [video, setVideoState] = useState(null);
  const urlRef = useRef(null);

  const setVideo = useCallback((next) => {
    if (urlRef.current && urlRef.current !== next?.url) {
      URL.revokeObjectURL(urlRef.current);
    }
    urlRef.current = next?.url ?? null;
    setVideoState(next);
  }, []);

  const clearVideo = useCallback(() => setVideo(null), [setVideo]);

  useEffect(
    () => () => {
      if (urlRef.current) URL.revokeObjectURL(urlRef.current);
    },
    [],
  );

  const value = useMemo(() => ({ video, setVideo, clearVideo }), [video, setVideo, clearVideo]);

  return <VideoContext.Provider value={value}>{children}</VideoContext.Provider>;
}

export function useVideo() {
  const context = useContext(VideoContext);
  if (!context) throw new Error('useVideo must be used inside <VideoProvider>.');
  return context;
}
