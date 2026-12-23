import { useCallback, useMemo, useRef, useState } from 'react';
import { Captions, CloudUpload, Download, LayoutTemplate, Plus, RefreshCw, TriangleAlert, Type } from 'lucide-react';
import Header from '../components/Header';
import ExportDialog from '../components/export/ExportDialog';
import VideoPlayer from '../components/VideoPlayer';
import CaptionEditor from '../components/captions/CaptionEditor';
import CaptionList from '../components/captions/CaptionList';
import CaptionOverlay from '../components/captions/CaptionOverlay';
import PlaybackClock from '../components/captions/PlaybackClock';
import Timeline from '../components/captions/Timeline';
import TranscriptionPanel from '../components/captions/TranscriptionPanel';
import { loadAccuracy } from '../components/captions/AccuracySettings';
import CreativeTextPanel from '../components/creative/CreativeTextPanel';
import { TemplateGallery } from '../components/styling/StyleLibrary';
import StylePanel from '../components/styling/StylePanel';
import WordStyler from '../components/styling/WordStyler';
import { Segmented } from '../components/styling/controls';
import { useCaptionStyle } from '../context/CaptionStyleContext';
import { useCaptions } from '../context/CaptionContext';
import { useVideo } from '../context/VideoContext';
import { useActiveCaption } from '../hooks/useActiveCaption';
import { useActiveItems } from '../hooks/useActiveItems';
import { useServiceStatus } from '../hooks/useServiceStatus';
import { useTranscription } from '../hooks/useTranscription';
import { resolveCaptionStyle } from '../utils/captionStyleUtils';
import { manualOverlay, suggestionToOverlay, transcriptFromCaptions } from '../utils/creativeUtils';
import { MIXED_LATIN_LANGUAGE } from '../utils/languages';
import { hasTamil } from '../utils/tamilRomanize';
import { needsAudioReview } from '../utils/captionReview';

const TOOLS = [
  { id: 'captions', label: 'Captions', icon: Captions },
  { id: 'templates', label: 'Templates', icon: LayoutTemplate },
  { id: 'text', label: 'Text', icon: Type },
];

/**
 * Editor layout – LEFT: tools (captions, templates, text) · CENTRE: video ·
 * RIGHT: settings for the selection (edit, style, position, animation) · BOTTOM: timeline.
 */
export default function Editor({ navigate }) {
  const { video } = useVideo();
  const captionState = useCaptions();
  const { captions, overlays, selectedId, meta } = captionState;
  const comparison = meta?.decoding?.opening_comparison;
  const service = useServiceStatus();
  const videoRef = useRef(null);
  const [language, setLanguage] = useState(MIXED_LATIN_LANGUAGE);
  const [regenerating, setRegenerating] = useState(false);
  const [tool, setTool] = useState('captions');
  const [panelTab, setPanelTab] = useState('edit');

  const transcription = useTranscription({
    onComplete: (apiCaptions, resultMeta) => {
      captionState.load(apiCaptions, resultMeta);
      setRegenerating(false);
    },
  });

  const activeId = useActiveCaption(videoRef, captions);
  const flagged = useMemo(() => captions.filter(needsAudioReview), [captions]);
  const duration = video?.duration ?? meta?.duration ?? null;

  // Advanced options come from Settings.
  const generate = () => transcription.start({ file: video.file, language, duration: video.duration, options: loadAccuracy() });

  const { select } = captionState;
  const handleSelect = useCallback(
    (item) => {
      select(item.id);
      if (videoRef.current) videoRef.current.currentTime = item.start;
    },
    [select],
  );

  // New items open in the Edit tab so they can be typed straight away.
  const addCaption = () => {
    captionState.add(videoRef.current?.currentTime ?? 0, duration);
    setPanelTab('edit');
  };
  const addTextOverlay = () => {
    captionState.addOverlays([manualOverlay(videoRef.current?.currentTime ?? 0, duration)]);
    setPanelTab('edit');
  };

  // ---- Styling ----
  const styleState = useCaptionStyle();
  const { style: globalStyle, updateStyle } = styleState;
  const [styleScope, setStyleScope] = useState('all');
  const [showGuides, setShowGuides] = useState(false);
  const [selectedWord, setSelectedWord] = useState(null); // { captionId, index }

  const activeCaption = captions.find((c) => c.id === activeId) ?? null;
  const activeOverlayIds = useActiveItems(videoRef, overlays);

  // Everything drawn on the video: the active speech caption plus active text overlays.
  const videoItems = useMemo(() => {
    const items = activeCaption ? [{ caption: activeCaption, style: resolveCaptionStyle(globalStyle, activeCaption) }] : [];
    for (const overlay of overlays) {
      if (activeOverlayIds.includes(overlay.id)) items.push({ caption: overlay, style: resolveCaptionStyle(globalStyle, overlay) });
    }
    return items;
  }, [activeCaption, overlays, activeOverlayIds, globalStyle]);

  const { setCaptionPosition } = captionState;
  const handleMove = useCallback(
    (id, position) => {
      const item = videoItems.find((i) => i.caption.id === id)?.caption;
      // Overlays and captions with their own position move independently; others move the global caption position.
      if (item?.kind === 'overlay' || item?.styling?.position) setCaptionPosition(id, position);
      else updateStyle({ position });
    },
    [videoItems, setCaptionPosition, updateStyle],
  );

  const handleOverlayWord = useCallback(
    (id, index) => {
      select(id);
      setSelectedWord({ captionId: id, index });
      setPanelTab('edit');
    },
    [select],
  );

  // ---- Creative text ----
  const transcript = useMemo(() => transcriptFromCaptions(captions), [captions]);
  const overlayTexts = useMemo(() => overlays.map((o) => o.text), [overlays]);
  const seekTo = useCallback((time) => {
    if (videoRef.current) videoRef.current.currentTime = time;
  }, []);
  const addSuggestionsToVideo = useCallback(
    (suggestions) => {
      captionState.addOverlays(suggestions.map(suggestionToOverlay));
      if (suggestions.length === 1) seekTo(suggestions[0].start);
    },
    [captionState, seekTo],
  );

  // ---- Export ----
  const [exportOpen, setExportOpen] = useState(false);

  if (!video) {
    return (
      <>
        <Header active="editor" />
        <main className="animate-page-in mx-auto flex max-w-lg flex-col items-center px-6 pt-24 pb-16 text-center">
          <CloudUpload className="size-8 text-zinc-500" />
          <h1 className="mt-4 text-2xl font-semibold tracking-tight text-white">No video yet</h1>
          <button type="button" onClick={() => navigate('/')} className="btn-primary mt-6 px-5 py-3">
            Upload a video
          </button>
        </main>
      </>
    );
  }

  const hasResult = meta !== null;
  const showGenerate = !hasResult || regenerating || transcription.status === 'running' || transcription.status === 'error';
  const selectedIndex = captions.findIndex((c) => c.id === selectedId);
  const selectedOverlayIndex = overlays.findIndex((o) => o.id === selectedId);
  const selectedIsOverlay = selectedOverlayIndex !== -1;
  const selectedCaption = selectedIndex !== -1 ? captions[selectedIndex] : selectedIsOverlay ? overlays[selectedOverlayIndex] : null;
  const lang = meta?.language ?? undefined;
  const selectedWordIndex = selectedWord && selectedWord.captionId === selectedId ? selectedWord.index : null;
  const showScriptToggle = captions.some((c) => hasTamil(c.text) || c.scriptBackup);

  const exportButton = video.audioOnly ? (
    <button type="button" disabled={!hasResult} className="btn-primary py-2" onClick={() => {
      const link = document.createElement('a');
      link.href = URL.createObjectURL(new Blob([JSON.stringify(captions, null, 2)], { type: 'application/json' }));
      link.download = `${video.name}.captions.json`;
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 1000);
    }}>Export JSON</button>
  ) : (
    <button type="button" onClick={() => setExportOpen(true)} className="btn-primary py-2">
      <Download className="size-4" />
      Export
    </button>
  );

  const editContent = (
    <CaptionEditor
      caption={selectedCaption}
      index={selectedIsOverlay ? selectedOverlayIndex : selectedIndex}
      total={selectedIsOverlay ? overlays.length : captions.length}
      captions={selectedIsOverlay ? overlays : captions}
      duration={duration}
      lang={lang}
      videoRef={videoRef}
      actions={captionState}
    >
      {selectedCaption && (
        <details className="group -mx-4 mt-4 border-t border-white/[0.06]" open={selectedWordIndex !== null || undefined}>
          <summary className="cursor-pointer list-none px-4 pt-3 text-xs font-medium text-zinc-400 hover:text-zinc-200">
            Style individual words
          </summary>
          <WordStyler
            caption={selectedCaption}
            style={resolveCaptionStyle(globalStyle, selectedCaption)}
            selectedIndex={selectedWordIndex}
            onSelectWord={(index) => setSelectedWord(index === null ? null : { captionId: selectedId, index })}
            onUpdateWord={(index, patch) => captionState.updateWordStyle(selectedCaption.id, index, patch)}
            onResetAll={() => captionState.clearWordStyles(selectedCaption.id)}
            lang={lang}
          />
        </details>
      )}
    </CaptionEditor>
  );

  return (
    <>
      <Header active="editor" action={exportButton} />

      <main className="mx-auto max-w-[1600px] px-3 pt-3 pb-6 sm:px-4 lg:px-6">
        <div className="grid gap-3 lg:grid-cols-[minmax(0,1fr)_340px] xl:h-[calc(100vh-15.5rem)] xl:min-h-[540px] xl:grid-cols-[320px_minmax(0,1fr)_340px]">
          {/* LEFT – tools */}
          <aside
            className="glass-panel order-2 flex max-h-[620px] min-h-[360px] flex-col overflow-hidden rounded-2xl lg:order-3 lg:col-span-2 xl:order-none xl:col-span-1 xl:max-h-none"
            aria-label="Tools"
          >
            <div className="flex gap-1 border-b border-white/[0.06] p-2" role="tablist" aria-label="Tools">
              {TOOLS.map((t) => (
                <button
                  key={t.id}
                  type="button"
                  role="tab"
                  aria-selected={tool === t.id}
                  onClick={() => setTool(t.id)}
                  className={`flex flex-1 cursor-pointer items-center justify-center gap-1.5 rounded-lg px-2 py-2 text-xs font-medium transition-colors ${
                    tool === t.id ? 'bg-white/[0.08] text-white' : 'text-zinc-400 hover:text-zinc-200'
                  }`}
                >
                  <t.icon className={`size-3.5 ${tool === t.id ? 'text-accent-300' : ''}`} />
                  {t.label}
                </button>
              ))}
            </div>

            <div className="flex min-h-0 flex-1 flex-col overflow-y-auto [scrollbar-width:thin]" role="tabpanel">
              {tool === 'captions' &&
                (showGenerate ? (
                  <TranscriptionPanel
                    transcription={transcription}
                    language={language}
                    onLanguageChange={setLanguage}
                    onGenerate={generate}
                    service={service}
                    onBack={hasResult && transcription.status !== 'running' ? () => { setRegenerating(false); transcription.reset(); } : null}
                  />
                ) : (
                  <>
                    <div className="flex flex-wrap items-center gap-2 border-b border-white/[0.06] px-3 py-2.5">
                      <p className="text-xs text-zinc-400">
                        {captions.length} caption{captions.length === 1 ? '' : 's'}
                        {meta?.languageName ? ` · ${meta.languageName}` : ''}
                      </p>
                      <div className="ml-auto flex items-center gap-1">
                        <button type="button" onClick={addCaption} className="btn-secondary px-2.5 py-1.5 text-xs" title="Add a caption at the current time">
                          <Plus className="size-3.5" />
                          Add
                        </button>
                        <button
                          type="button"
                          onClick={() => setRegenerating(true)}
                          className="icon-btn size-8"
                          aria-label="Generate again"
                          title="Generate again"
                        >
                          <RefreshCw className="size-3.5" />
                        </button>
                      </div>
                      {showScriptToggle && (
                        <div className="w-full" title="Tanglish writes Tamil words in English letters">
                          <Segmented
                            label="Show captions in"
                            size="sm"
                            value={captions.some((c) => c.scriptBackup) ? 'tanglish' : 'tamil'}
                            onChange={(script) => captionState.setScript(script)}
                            options={[
                              { value: 'tamil', label: 'தமிழ்' },
                              { value: 'tanglish', label: 'Tanglish' },
                            ]}
                          />
                        </div>
                      )}
                      {meta?.model && <p className="w-full text-xs text-zinc-400">{meta.model} · {meta.device?.toUpperCase()} · {meta.processingSeconds}s</p>}
                      {meta?.decoding?.speeds?.length > 1 && (
                        <p className="w-full text-xs text-zinc-400">
                          Selected {meta.decoding.selected_speed}× from three passes · {meta.decoding.consensus_corrections} word corrections
                          {meta.decoding.english_checked && ` · ${meta.decoding.phrase_corrections} name corrections`}
                        </p>
                      )}
                      {meta?.decoding?.inspector && (
                        <p className="w-full text-xs text-zinc-400">
                          Qwen3 · {meta.decoding.inspector.status === 'no_candidates' ? 'No AI lines to check' :
                            meta.decoding.inspector.status === 'unavailable' ? 'Inspection unavailable' :
                            <>
                              {meta.decoding.inspector.status === 'incomplete' && 'Partial inspection · '}
                              {meta.decoding.inspector.lines_checked} lines checked · {meta.decoding.inspector.lines_flagged} flagged · {meta.decoding.inspector.changed} words changed
                            </>}
                        </p>
                      )}
                      {comparison && (
                        <details className="w-full text-xs leading-relaxed text-zinc-300">
                          <summary className="cursor-pointer">
                            First {comparison.through}s · {(100 * comparison.wer).toFixed(1)}% word error rate before review
                          </summary>
                          <p className="mt-1 text-zinc-400">With vocabulary hints · {comparison.errors} errors against {comparison.reference_words} words</p>
                          <p className="mt-2 font-medium">Generated</p>
                          <p>{comparison.actual || 'No words detected'}</p>
                          <p className="mt-2 font-medium text-emerald-300">Reviewed</p>
                          <p>{comparison.expected}</p>
                        </details>
                      )}
                      {flagged.length > 0 && (
                        <button type="button" className="text-xs text-amber-300 hover:underline" onClick={() => {
                          const current = captions.findIndex((c) => c.id === selectedId);
                          handleSelect(captions.slice(current + 1).find(needsAudioReview) ?? flagged[0]);
                          setPanelTab('edit');
                        }}>
                          Check audio · {flagged.length} flagged · Next →
                        </button>
                      )}
                      {meta?.warnings?.length > 0 && (
                        <ul className="w-full space-y-0.5 text-[11px] text-amber-300/90">
                          {meta.warnings.map((w) => (
                            <li key={w}>{w}</li>
                          ))}
                        </ul>
                      )}
                    </div>
                    {captions.length === 0 ? (
                      <div className="flex flex-1 flex-col items-center justify-center p-8 text-center">
                        <p className="text-sm font-medium text-zinc-200">No speech found</p>
                        <p className="mt-1 text-xs text-zinc-500">Add captions yourself, or try another language.</p>
                      </div>
                    ) : (
                      <CaptionList
                        captions={captions}
                        activeId={activeId}
                        selectedId={selectedId}
                        lang={lang}
                        onSelect={(c) => {
                          handleSelect(c);
                          setPanelTab('edit');
                        }}
                        videoRef={videoRef}
                      />
                    )}
                  </>
                ))}

              {regenerating && tool === 'captions' && transcription.status !== 'running' && hasResult && (
                <p className="mx-4 mb-4 flex items-start gap-2 rounded-xl bg-amber-400/[0.08] px-3 py-2 text-xs text-amber-200/90">
                  <TriangleAlert className="mt-0.5 size-3.5 shrink-0" />
                  This replaces all captions, including your edits.
                </p>
              )}

              {tool === 'templates' && <TemplateGallery style={globalStyle} onApplyTemplate={styleState.applyTemplate} />}

              {tool === 'text' && (
                <>
                  <div className="border-b border-white/[0.06] p-3">
                    <button type="button" onClick={addTextOverlay} className="btn-secondary w-full">
                      <Type className="size-4" />
                      Add your own text
                    </button>
                  </div>
                  {!video.audioOnly && <CreativeTextPanel
                    transcript={transcript}
                    overlayTexts={overlayTexts}
                    onAddSuggestions={addSuggestionsToVideo}
                    onSeek={seekTo}
                  />}
                </>
              )}
            </div>
          </aside>

          {/* CENTRE – video */}
          <section className="glass-panel order-1 flex min-h-0 flex-col gap-2 rounded-2xl p-3 sm:p-4 xl:order-none" aria-label="Video">
            <div className="flex min-h-0 flex-1 items-center justify-center">
              <div className="w-full">
                <VideoPlayer
                  slowPreview={!hasResult || transcription.status === 'running'}
                  ref={videoRef}
                  src={video.url}
                  width={video.width}
                  height={video.height}
                  duration={video.duration}
                  maxHeight="max(240px, min(calc(100vh - 22rem), 720px))"
                  controlsBelow
                >
                  <CaptionOverlay
                    items={videoItems}
                    lang={lang}
                    videoRef={videoRef}
                    interactive
                    showGuides={showGuides || panelTab === 'position'}
                    selectedId={selectedId}
                    selectedWord={selectedWord && { id: selectedWord.captionId, index: selectedWord.index }}
                    onSelect={(id) => {
                      select(id);
                      setPanelTab('edit');
                    }}
                    onSelectWord={handleOverlayWord}
                    onMove={handleMove}
                  />
                </VideoPlayer>
              </div>
            </div>
            <div className="flex items-center justify-between gap-3 px-1">
              <PlaybackClock videoRef={videoRef} duration={duration} />
              <p className="hidden truncate text-xs text-zinc-500 sm:block" title={video.name}>
                {video.name}
              </p>
            </div>
          </section>

          {/* RIGHT – settings for the selection */}
          <aside className="glass-panel order-3 flex max-h-[680px] min-h-[360px] flex-col overflow-hidden rounded-2xl lg:order-2 xl:order-none xl:max-h-none" aria-label="Settings for the selection">
            <StylePanel
              tab={panelTab}
              onTabChange={setPanelTab}
              editContent={editContent}
              scope={styleScope}
              onScopeChange={setStyleScope}
              globalStyle={globalStyle}
              styleActions={styleState}
              caption={selectedCaption}
              captionActions={captionState}
              showGuides={showGuides}
              onShowGuidesChange={setShowGuides}
            />
          </aside>
        </div>

        {/* BOTTOM – timeline */}
        <Timeline
          captions={captions}
          overlays={overlays}
          duration={duration}
          videoRef={videoRef}
          selectedId={selectedId}
          onSelect={(item) => {
            handleSelect(item);
            setPanelTab('edit');
          }}
        />
      </main>

      <ExportDialog
        open={exportOpen}
        onClose={() => setExportOpen(false)}
        video={video}
        captions={captions}
        overlays={overlays}
        globalStyle={globalStyle}
        lang={lang}
      />
    </>
  );
}
