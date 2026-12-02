import { useCallback, useEffect, useState } from 'react';
import { CaptionProvider } from './context/CaptionContext';
import { CaptionStyleProvider } from './context/CaptionStyleContext';
import { CreativeProvider } from './context/CreativeContext';
import { VideoProvider } from './context/VideoContext';
import Editor from './pages/Editor';
import Home from './pages/Home';
import Settings from './pages/Settings';

// Minimal hash router – avoids an extra dependency for a few pages.
function getPath() {
  return window.location.hash.replace(/^#/, '') || '/';
}

export default function App() {
  const [path, setPath] = useState(getPath);

  useEffect(() => {
    const onHashChange = () => {
      setPath(getPath());
      window.scrollTo({ top: 0 });
    };
    window.addEventListener('hashchange', onHashChange);
    return () => window.removeEventListener('hashchange', onHashChange);
  }, []);

  const navigate = useCallback((to) => {
    window.location.hash = to;
  }, []);

  let page;
  if (path === '/editor') page = <Editor navigate={navigate} />;
  else if (path === '/settings') page = <Settings />;
  else page = <Home navigate={navigate} />;

  return (
    <VideoProvider>
      <CaptionProvider>
        <CaptionStyleProvider>
          <CreativeProvider>
            <div className="relative min-h-screen overflow-x-clip">
              {/* Subtle backdrop */}
              <div
                aria-hidden="true"
                className="pointer-events-none fixed inset-0 bg-[radial-gradient(ellipse_80%_50%_at_50%_-10%,rgba(124,58,237,0.12),transparent),radial-gradient(ellipse_60%_40%_at_100%_100%,rgba(79,70,229,0.06),transparent)]"
              />
              <div key={path} className="animate-page-in relative">
                {page}
              </div>
            </div>
          </CreativeProvider>
        </CaptionStyleProvider>
      </CaptionProvider>
    </VideoProvider>
  );
}
