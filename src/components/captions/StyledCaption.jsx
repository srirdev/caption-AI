import { Fragment, memo, useMemo, useRef } from 'react';
import { useCaptionAnimator } from '../../hooks/useCaptionAnimator';
import { graphemes } from '../../utils/captionAnimation';
import { buildWordModels, captionBlockCss, wordCss } from '../../utils/captionStyleUtils';

/**
 * Renders one caption with its resolved style. Word spans follow the DOM
 * contract used by useCaptionAnimator; animation is driven by `source`.
 *
 * Used by the video overlay and by template / animation preview cards.
 */
const StyledCaption = memo(function StyledCaption({ caption, style, source, lang, selectedIndex = null }) {
  const rootRef = useRef(null);
  const lines = useMemo(() => buildWordModels(caption, style), [caption, style]);
  const typewriter = style.animation.type === 'typewriter';

  const animationModel = useMemo(
    () => ({
      span: { start: caption.start, end: caption.end },
      words: lines.flat().map((w) => ({ start: w.start, end: w.end, graphemes: graphemes(w.text).length })),
      style,
    }),
    [caption.start, caption.end, lines, style],
  );

  useCaptionAnimator(rootRef, source, animationModel);

  return (
    <div ref={rootRef} className="cc-root">
      <div data-cc-anim className="cc-box" lang={lang} dir="auto" style={captionBlockCss(style)}>
        {lines.map((line, lineIndex) => (
          <Fragment key={lineIndex}>
            {lineIndex > 0 && <br />}
            {line.map((word, i) => (
              <Fragment key={word.index}>
                {i > 0 && ' '}
                <span
                  data-cc-word=""
                  data-index={word.index}
                  data-selected={selectedIndex === word.index ? '' : undefined}
                  className="cc-word"
                  style={wordCss(word, style)}
                >
                  {typewriter
                    ? graphemes(word.text).map((g, gi) => (
                        <span key={gi} data-cc-ch="">
                          {g}
                        </span>
                      ))
                    : word.text}
                </span>
              </Fragment>
            ))}
          </Fragment>
        ))}
      </div>
    </div>
  );
});

export default StyledCaption;
