import Icon from './Icon'
import { useTheme } from '../hooks/useTheme'

export default function ThemeToggle({ className = '' }: { className?: string }) {
  const { isDark, toggleTheme } = useTheme()
  return (
    <button
      type="button"
      onClick={toggleTheme}
      aria-label={isDark ? 'Switch to light mode' : 'Switch to dark mode'}
      title={isDark ? 'Switch to light folio' : 'Switch to dark obsidian'}
      className={`inline-flex h-9 w-9 shrink-0 items-center justify-center rounded border border-outline-variant bg-surface-lowest text-on-surface-variant transition-colors duration-state-change ease-state-change hover:bg-surface-low hover:text-on-surface focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary ${className}`}
    >
      <Icon name={isDark ? 'sun' : 'moon'} size={17} />
    </button>
  )
}
