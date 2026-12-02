import { createContext, useCallback, useContext, useEffect, useMemo, useReducer, useRef } from 'react';
import { useVideo } from './VideoContext';
import {
  createCaption,
  formatCaptionId,
  fromApiCaptions,
  mergeCaptions,
  nextSequence,
  resetCaption,
  sortCaptions,
  splitCaption,
  updateCaptionText,
} from '../utils/captionUtils';
import { cleanStyling, withCaptionPosition, withCaptionStyle, withWordStyle } from '../utils/captionStyleUtils';
import { hasTamil, romanizeText } from '../utils/tamilRomanize';

const CaptionContext = createContext(null);

const initialState = {
  videoUrl: null,
  captions: [],
  // Creative text overlays (Phase 4): an independent layer with the same shape
  // and Phase 3 `styling` as captions, plus { kind: 'overlay', category, suggestionId }.
  overlays: [],
  selectedId: null,
  meta: null, // { language, languageName, languageProbability, languageSource, duration, wordTimestamps, model }
};

const isOverlayId = (state, id) => state.overlays.some((o) => o.id === id);

/** Applies `fn` to the caption or overlay with this id. */
function mapCaption(state, id, fn) {
  if (isOverlayId(state, id)) {
    return { ...state, overlays: state.overlays.map((o) => (o.id === id ? fn(o) : o)) };
  }
  return { ...state, captions: state.captions.map((c) => (c.id === id ? fn(c) : c)) };
}

function nextOverlayId(overlays) {
  const max = overlays.reduce((m, o) => Math.max(m, Number(/^overlay_(\d+)$/.exec(o.id)?.[1] ?? 0)), 0);
  return `overlay_${String(max + 1).padStart(3, '0')}`;
}

function reducer(state, action) {
  switch (action.type) {
    case 'reset_for_video':
      return { ...initialState, videoUrl: action.videoUrl };

    case 'load': {
      const captions = fromApiCaptions(action.captions);
      return { ...state, captions, meta: action.meta, selectedId: captions[0]?.id ?? null };
    }

    case 'clear':
      return { ...initialState, videoUrl: state.videoUrl, overlays: state.overlays };

    case 'select':
      return { ...state, selectedId: action.id };

    case 'update_text':
      return mapCaption(state, action.id, (c) => updateCaptionText(c, action.text));

    case 'update_timing': {
      const next = mapCaption(state, action.id, (c) => ({ ...c, start: action.start, end: action.end }));
      return { ...next, captions: sortCaptions(next.captions), overlays: sortCaptions(next.overlays) };
    }

    case 'add':
      return {
        ...state,
        captions: sortCaptions([...state.captions, action.caption]),
        selectedId: action.caption.id,
      };

    case 'add_overlays': {
      let overlays = state.overlays;
      for (const item of action.overlays) {
        overlays = [...overlays, { ...item, id: nextOverlayId(overlays) }];
      }
      const added = overlays.slice(state.overlays.length);
      return { ...state, overlays: sortCaptions(overlays), selectedId: added.at(-1)?.id ?? state.selectedId };
    }

    case 'duplicate_overlay': {
      const source = state.overlays.find((o) => o.id === action.id);
      if (!source) return state;
      const copy = { ...structuredClone(source), id: nextOverlayId(state.overlays), source: 'manual', suggestionId: null };
      return { ...state, overlays: sortCaptions([...state.overlays, copy]), selectedId: copy.id };
    }

    case 'delete': {
      if (isOverlayId(state, action.id)) {
        return {
          ...state,
          overlays: state.overlays.filter((o) => o.id !== action.id),
          selectedId: state.selectedId === action.id ? null : state.selectedId,
        };
      }
      const index = state.captions.findIndex((c) => c.id === action.id);
      if (index === -1) return state;
      const captions = state.captions.filter((c) => c.id !== action.id);
      const neighbour = captions[Math.min(index, captions.length - 1)];
      return {
        ...state,
        captions,
        selectedId: state.selectedId === action.id ? neighbour?.id ?? null : state.selectedId,
      };
    }

    case 'replace_with': {
      // Replace one caption with one or more captions (split / merge).
      const captions = state.captions
        .filter((c) => !action.removeIds.includes(c.id))
        .concat(action.captions);
      return { ...state, captions: sortCaptions(captions), selectedId: action.selectId };
    }

    case 'reset_caption': {
      const next = mapCaption(state, action.id, resetCaption);
      return { ...next, captions: sortCaptions(next.captions) };
    }

    // ---- Styling (Phase 3) – never touches text or timing ----
    case 'caption_style':
      return mapCaption(state, action.id, (c) => withCaptionStyle(c, action.patch));

    case 'caption_position':
      return mapCaption(state, action.id, (c) => withCaptionPosition(c, action.position));

    case 'word_style':
      return mapCaption(state, action.id, (c) => withWordStyle(c, action.index, action.patch));

    case 'clear_word_styles':
      return mapCaption(state, action.id, (c) =>
        c.styling?.words ? { ...c, styling: cleanStyling({ ...c.styling, words: undefined }) } : c,
      );

    case 'set_script': {
      // Display preference only (Tamil script <-> Tanglish romanization); never changes what was recognized.
      // Token counts are preserved, so engine word timings stay attached to the same words.
      const captions = state.captions.map((c) => {
        if (action.script === 'tanglish') {
          if (c.scriptBackup || !hasTamil(c.text)) return c;
          const text = romanizeText(c.text);
          return {
            ...c,
            text,
            words: c.words.map((w) => ({ ...w, text: romanizeText(w.text) })),
            scriptBackup: { text: c.text, words: c.words, romanized: text },
          };
        }
        if (!c.scriptBackup || c.text !== c.scriptBackup.romanized) return c; // edited since conversion: keep user text
        const { scriptBackup, ...rest } = c;
        return { ...rest, text: scriptBackup.text, words: scriptBackup.words };
      });
      return { ...state, captions, script: action.script };
    }


    case 'clear_styling':
      return {
        ...state,
        captions: state.captions.map((c) =>
          (action.id === undefined || c.id === action.id) && c.styling ? { ...c, styling: undefined } : c,
        ),
      };

    default:
      return state;
  }
}

/**
 * Caption state for the current editing session. Lives above the router so
 * edits survive navigation, and resets whenever the selected video changes.
 */
export function CaptionProvider({ children }) {
  const { video } = useVideo();
  const [state, dispatch] = useReducer(reducer, initialState);
  const stateRef = useRef(state);
  stateRef.current = state;

  const videoUrl = video?.url ?? null;
  useEffect(() => {
    if (stateRef.current.videoUrl !== videoUrl) dispatch({ type: 'reset_for_video', videoUrl });
  }, [videoUrl]);

  const actions = useMemo(
    () => ({
      load: (captions, meta) => dispatch({ type: 'load', captions, meta }),
      clear: () => dispatch({ type: 'clear' }),
      select: (id) => dispatch({ type: 'select', id }),
      updateText: (id, text) => dispatch({ type: 'update_text', id, text }),
      updateTiming: (id, start, end) => dispatch({ type: 'update_timing', id, start, end }),
      remove: (id) => dispatch({ type: 'delete', id }),
      resetCaption: (id) => dispatch({ type: 'reset_caption', id }),

      /** Caption-level style override (patch null clears it). */
      updateCaptionStyle: (id, patch) => dispatch({ type: 'caption_style', id, patch }),
      /** Normalized position override for one caption (null = follow global). */
      setCaptionPosition: (id, position) => dispatch({ type: 'caption_position', id, position }),
      /** Word-level style override (patch null resets the word). */
      updateWordStyle: (id, index, patch) => dispatch({ type: 'word_style', id, index, patch }),
      /** Resets every word override in one caption. */
      clearWordStyles: (id) => dispatch({ type: 'clear_word_styles', id }),

      /** Adds creative text overlays (Phase 4). Items: { text, start, end, category, styling, … }. */
      addOverlays: (overlays) =>
        dispatch({
          type: 'add_overlays',
          overlays: overlays.map((o) => ({ kind: 'overlay', words: [], original: null, source: 'ai', ...o })),
        }),
      duplicateOverlay: (id) => dispatch({ type: 'duplicate_overlay', id }),
      /** Removes all styling overrides from one caption, or from every caption when id is omitted. */
      clearStyling: (id) => dispatch({ type: 'clear_styling', id }),
      /** 'tamil' | 'tanglish' – optional display conversion of Tamil-script captions. */
      setScript: (script) => dispatch({ type: 'set_script', script }),

      add: (time, duration) => {
        const id = formatCaptionId(nextSequence(stateRef.current.captions));
        const caption = createCaption(id, time, duration);
        dispatch({ type: 'add', caption });
        return caption;
      },

      /** Returns an error message, or null on success. */
      split: (id, charIndex) => {
        const caption = stateRef.current.captions.find((c) => c.id === id);
        if (!caption) return 'Caption not found.';
        try {
          const secondId = formatCaptionId(nextSequence(stateRef.current.captions));
          const [first, second] = splitCaption(caption, charIndex, secondId);
          dispatch({ type: 'replace_with', removeIds: [id], captions: [first, second], selectId: first.id });
          return null;
        } catch (error) {
          return error.message;
        }
      },

      /** Merges a caption with the one after it. Returns an error message or null. */
      mergeWithNext: (id) => {
        const { captions } = stateRef.current;
        const index = captions.findIndex((c) => c.id === id);
        const next = captions[index + 1];
        if (index === -1 || !next) return 'There is no next caption to merge with.';
        const merged = mergeCaptions(captions[index], next);
        dispatch({ type: 'replace_with', removeIds: [id, next.id], captions: [merged], selectId: merged.id });
        return null;
      },
    }),
    [],
  );

  const getCaptions = useCallback(() => stateRef.current.captions, []);

  // Captions from a previous video are never exposed while the reset is pending.
  const current = state.videoUrl === videoUrl ? state : { ...initialState, videoUrl };

  const value = useMemo(
    () => ({ ...current, ...actions, getCaptions }),
    [current, actions, getCaptions],
  );

  return <CaptionContext.Provider value={value}>{children}</CaptionContext.Provider>;
}

export function useCaptions() {
  const context = useContext(CaptionContext);
  if (!context) throw new Error('useCaptions must be used inside <CaptionProvider>.');
  return context;
}
