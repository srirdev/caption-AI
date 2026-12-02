import { ChevronDown } from 'lucide-react';
import { useId } from 'react';
import { CAPTION_FONTS, fontStack } from '../../data/captionFonts';

export function SectionTitle({ children, action }) {
  return (
    <div className="mb-2.5 flex items-center justify-between gap-2">
      <h3 className="text-[11px] font-semibold tracking-wider text-zinc-500 uppercase">{children}</h3>
      {action}
    </div>
  );
}

export function Section({ title, action, children, className = '' }) {
  return (
    <section className={`border-b border-white/[0.06] px-4 py-4 last:border-b-0 ${className}`}>
      {title && <SectionTitle action={action}>{title}</SectionTitle>}
      <div className="space-y-3">{children}</div>
    </section>
  );
}

export function Slider({ label, value, min, max, step = 0.01, onChange, format = (v) => v, disabled = false }) {
  const id = useId();
  const percent = ((value - min) / (max - min)) * 100;
  return (
    <div className={disabled ? 'opacity-40' : ''}>
      <div className="mb-1.5 flex items-center justify-between text-xs">
        <label htmlFor={id} className="text-zinc-400">
          {label}
        </label>
        <span className="font-mono text-[11px] text-zinc-300 tabular-nums">{format(value)}</span>
      </div>
      <input
        id={id}
        type="range"
        min={min}
        max={max}
        step={step}
        value={value}
        disabled={disabled}
        onChange={(e) => onChange(Number(e.target.value))}
        className="seek-range block w-full disabled:cursor-not-allowed"
        style={{ '--progress': `${Math.min(100, Math.max(0, percent))}%` }}
      />
    </div>
  );
}

const SWATCHES = ['#FFFFFF', '#FFD60A', '#FF7A00', '#FF5C8A', '#A3E635', '#22D3EE', '#8B5CF6', '#111111'];

/** Colour input with quick swatches. `onClear` adds a "Default" option. */
export function ColorField({ label, value, onChange, onClear, clearLabel = 'Default', swatches = SWATCHES }) {
  const id = useId();
  const isSet = Boolean(value);
  return (
    <div>
      <div className="mb-1.5 flex items-center justify-between text-xs">
        <label htmlFor={id} className="text-zinc-400">
          {label}
        </label>
        {onClear && isSet && (
          <button type="button" onClick={onClear} className="cursor-pointer text-[11px] text-zinc-500 hover:text-zinc-200">
            {clearLabel}
          </button>
        )}
      </div>
      <div className="flex items-center gap-2">
        <label
          className="relative size-8 shrink-0 cursor-pointer overflow-hidden rounded-lg border border-white/15"
          style={{
            background: isSet
              ? value
              : 'repeating-conic-gradient(#3f3f46 0% 25%, #27272a 0% 50%) 50% / 10px 10px',
          }}
        >
          <input
            id={id}
            type="color"
            value={isSet ? value : '#ffffff'}
            onChange={(e) => onChange(e.target.value.toUpperCase())}
            className="absolute inset-0 cursor-pointer opacity-0"
          />
        </label>
        <div className="flex flex-wrap gap-1">
          {swatches.map((swatch) => (
            <button
              key={swatch}
              type="button"
              onClick={() => onChange(swatch)}
              aria-label={`Use ${swatch}`}
              title={swatch}
              className={`size-5 cursor-pointer rounded-md border transition-transform hover:scale-110 ${
                value?.toUpperCase() === swatch ? 'border-accent-300 ring-1 ring-accent-300' : 'border-white/15'
              }`}
              style={{ background: swatch }}
            />
          ))}
        </div>
      </div>
    </div>
  );
}

export function Segmented({ options, value, onChange, label, size = 'md' }) {
  return (
    <div role="radiogroup" aria-label={label} className="flex rounded-xl border border-white/[0.08] bg-white/[0.03] p-0.5">
      {options.map((option) => {
        const Icon = option.icon;
        const selected = option.value === value;
        return (
          <button
            key={String(option.value)}
            type="button"
            role="radio"
            aria-checked={selected}
            disabled={option.disabled}
            aria-label={option.ariaLabel ?? option.label}
            title={option.title ?? option.label}
            onClick={() => onChange(option.value)}
            className={`flex flex-1 cursor-pointer items-center justify-center gap-1.5 rounded-[10px] font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-35 ${
              size === 'sm' ? 'px-2 py-1 text-[11px]' : 'px-2.5 py-1.5 text-xs'
            } ${selected ? 'bg-white/[0.1] text-white shadow-sm' : 'text-zinc-400 hover:text-zinc-200'}`}
          >
            {Icon && <Icon className="size-3.5" />}
            {(!Icon || option.showLabel) && option.label}
          </button>
        );
      })}
    </div>
  );
}

/** Square toggle button (bold / italic / underline …). */
export function ToggleButton({ pressed, onClick, label, icon: Icon, mixed = false }) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-pressed={mixed ? 'mixed' : pressed}
      aria-label={label}
      title={label}
      className={`flex h-8 flex-1 cursor-pointer items-center justify-center rounded-lg border text-xs font-semibold transition-colors ${
        pressed
          ? 'border-accent-400/50 bg-accent-500/20 text-white'
          : 'border-white/[0.08] bg-white/[0.03] text-zinc-400 hover:text-zinc-100'
      }`}
    >
      {Icon ? <Icon className="size-4" /> : label}
    </button>
  );
}

export function Switch({ checked, onChange, label, description, disabled = false }) {
  const id = useId();
  return (
    <div className={`flex items-start justify-between gap-3 ${disabled ? 'opacity-40' : ''}`}>
      <label htmlFor={id} className="min-w-0 cursor-pointer">
        <span className="block text-xs text-zinc-300">{label}</span>
        {description && <span className="mt-0.5 block text-[11px] leading-snug text-zinc-500">{description}</span>}
      </label>
      <button
        id={id}
        type="button"
        role="switch"
        aria-checked={checked}
        disabled={disabled}
        onClick={() => onChange(!checked)}
        className={`relative mt-0.5 h-5 w-9 shrink-0 cursor-pointer rounded-full transition-colors disabled:cursor-not-allowed ${
          checked ? 'bg-accent-500' : 'bg-white/15'
        }`}
      >
        <span
          className={`absolute top-0.5 left-0.5 size-4 rounded-full bg-white shadow transition-transform ${
            checked ? 'translate-x-4' : ''
          }`}
        />
      </button>
    </div>
  );
}

/** Font picker. `inheritLabel` adds a first option meaning "no override" (value null). */
export function FontSelect({ label, value, onChange, inheritLabel }) {
  const id = useId();
  return (
    <div>
      <label htmlFor={id} className="mb-1.5 block text-xs text-zinc-400">
        {label}
      </label>
      <div className="flex items-center gap-2">
        <select
          id={id}
          value={value ?? ''}
          onChange={(e) => onChange(e.target.value || null)}
          className="h-9 min-w-0 flex-1 cursor-pointer rounded-lg border border-white/10 bg-ink-800 px-2.5 text-sm text-zinc-100 outline-none focus:border-accent-400/60"
        >
          {inheritLabel && <option value="">{inheritLabel}</option>}
          {CAPTION_FONTS.map((font) => (
            <option key={font.id} value={font.id} style={{ fontFamily: fontStack(font.id) }}>
              {font.label}
            </option>
          ))}
        </select>
        <span
          aria-hidden="true"
          className="flex h-9 w-14 shrink-0 items-center justify-center rounded-lg border border-white/10 bg-ink-800 text-base text-zinc-100"
          style={{ fontFamily: value ? fontStack(value) : undefined }}
          title="Aa தமிழ்"
        >
          Aa அ
        </span>
      </div>
    </div>
  );
}

/** Collapsed group for less common settings ("Show users only what they need"). */
export function Advanced({ children, label = 'More options', defaultOpen = false }) {
  return (
    <details className="group border-b border-white/[0.06] last:border-b-0" open={defaultOpen || undefined}>
      <summary className="flex cursor-pointer list-none items-center justify-between px-4 py-3 text-xs font-medium text-zinc-400 hover:text-zinc-200">
        {label}
        <ChevronDown className="size-3.5 transition-transform group-open:rotate-180" />
      </summary>
      <div className="space-y-3 px-4 pb-4">{children}</div>
    </details>
  );
}
