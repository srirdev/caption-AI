import { useVideo } from '../context/VideoContext';

export function Logo() {
  return (
    <a href="#/" className="group flex items-center gap-2.5" aria-label="CaptionCraft AI home">
      <span className="relative flex size-8 items-center justify-center rounded-[10px] bg-linear-to-br from-accent-400 to-indigo-500 shadow-[0_6px_20px_-6px_rgba(139,92,246,0.8)] transition-transform duration-300 group-hover:scale-105">
        <svg viewBox="0 0 20 20" className="size-4" fill="none" aria-hidden="true">
          <path
            d="M3.5 6h13M3.5 10h8.5M3.5 14h10"
            stroke="white"
            strokeWidth="2"
            strokeLinecap="round"
          />
        </svg>
      </span>
      <span className="hidden text-[15px] font-semibold tracking-tight text-white sm:inline">
        CaptionCraft <span className="text-accent-300">AI</span>
      </span>
    </a>
  );
}

/**
 * @param {string} active – id of the active nav item
 * @param {React.ReactNode} action – page-specific primary action
 */
export default function Header({ active = 'home', action }) {
  const { video } = useVideo();
  // "Editor" is only offered once there is a video to edit.
  const items = [
    { id: 'home', label: 'Home', href: '#/' },
    ...(video ? [{ id: 'editor', label: 'Editor', href: '#/editor' }] : []),
    { id: 'settings', label: 'Settings', href: '#/settings' },
  ];

  return (
    <header className="sticky top-0 z-30 border-b border-white/[0.06] bg-ink-950/80 backdrop-blur-xl">
      <div className="mx-auto flex h-14 max-w-[1600px] items-center gap-2 px-4 sm:gap-3 sm:px-6 lg:px-8">
        <Logo />

        <nav className="ml-2 flex items-center gap-0.5 sm:ml-4" aria-label="Main">
          {items.map((item) => (
            <a
              key={item.id}
              href={item.href}
              aria-current={active === item.id ? 'page' : undefined}
              className={`relative rounded-lg px-2.5 py-1.5 text-[13px] font-medium transition-colors sm:px-3 ${
                active === item.id ? 'bg-white/[0.08] text-white' : 'text-zinc-400 hover:text-zinc-100'
              }`}
            >
              {item.label}
            </a>
          ))}
        </nav>

        {action && <div className="ml-auto flex items-center gap-2">{action}</div>}
      </div>
    </header>
  );
}
