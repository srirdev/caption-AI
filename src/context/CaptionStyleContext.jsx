import { createContext, useContext, useEffect, useMemo, useReducer } from 'react';
import { ANIMATION_IDS, DEFAULT_CAPTION_STYLE, getTemplate, templateStyle } from '../data/captionTemplates';
import { mergeStyle } from '../utils/captionStyleUtils';

const STORAGE_KEY = 'captioncraft.captionStyle.v1';

const CaptionStyleContext = createContext(null);

/** Loads the saved style, merged over defaults so older saves stay valid. */
function loadInitialStyle() {
  try {
    const saved = JSON.parse(localStorage.getItem(STORAGE_KEY));
    if (saved && typeof saved === 'object') {
      const style = mergeStyle(DEFAULT_CAPTION_STYLE, saved);
      if (!ANIMATION_IDS.has(style.animation.type)) style.animation = DEFAULT_CAPTION_STYLE.animation;
      if (!getTemplate(style.templateId)) style.templateId = DEFAULT_CAPTION_STYLE.templateId;
      return style;
    }
  } catch {
    // Ignore unreadable storage.
  }
  return { ...templateStyle(DEFAULT_CAPTION_STYLE.templateId), modified: false };
}

function reducer(style, action) {
  switch (action.type) {
    case 'apply_template':
      return { ...templateStyle(action.id), modified: false };
    case 'update':
      return { ...mergeStyle(style, action.patch), modified: true };
    case 'reset':
      return { ...templateStyle(style.templateId), modified: false };
    default:
      return style;
  }
}

/**
 * Global caption style (applies to every caption unless a caption or word
 * overrides it). Persisted to localStorage so a favourite look is remembered.
 */
export function CaptionStyleProvider({ children }) {
  const [style, dispatch] = useReducer(reducer, undefined, loadInitialStyle);

  useEffect(() => {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(style));
    } catch {
      // Storage may be full or disabled – styling still works for this session.
    }
  }, [style]);

  const actions = useMemo(
    () => ({
      applyTemplate: (id) => dispatch({ type: 'apply_template', id }),
      updateStyle: (patch) => dispatch({ type: 'update', patch }),
      resetStyle: () => dispatch({ type: 'reset' }),
    }),
    [],
  );

  const value = useMemo(() => ({ style, ...actions }), [style, actions]);
  return <CaptionStyleContext.Provider value={value}>{children}</CaptionStyleContext.Provider>;
}

export function useCaptionStyle() {
  const context = useContext(CaptionStyleContext);
  if (!context) throw new Error('useCaptionStyle must be used inside <CaptionStyleProvider>.');
  return context;
}
