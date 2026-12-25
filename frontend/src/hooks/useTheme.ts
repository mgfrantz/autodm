import { useCallback, useEffect, useState } from 'react'

export type Theme = 'light' | 'dark'

const THEME_KEY = 'autodm-theme'

function readStoredTheme(): Theme {
  try {
    if (typeof localStorage !== 'undefined' && localStorage.getItem(THEME_KEY) === 'dark') {
      return 'dark'
    }
  } catch {
    /* ignore storage restrictions */
  }
  return 'light'
}

function applyTheme(theme: Theme) {
  if (typeof document === 'undefined') return
  document.documentElement.classList.toggle('dark', theme === 'dark')
  const meta = document.querySelector('meta[name="theme-color"]')
  if (meta) {
    meta.setAttribute('content', theme === 'dark' ? '#111414' : '#F8FAF9')
  }
}

export function useTheme() {
  const [theme, setThemeState] = useState<Theme>(readStoredTheme)

  useEffect(() => {
    applyTheme(theme)
  }, [theme])

  const setTheme = useCallback((next: Theme) => {
    try {
      if (typeof localStorage !== 'undefined') {
        localStorage.setItem(THEME_KEY, next)
      }
    } catch {
      /* ignore */
    }
    applyTheme(next)
    setThemeState(next)
  }, [])

  const toggleTheme = useCallback(() => {
    setTheme(theme === 'dark' ? 'light' : 'dark')
  }, [theme, setTheme])

  return { theme, isDark: theme === 'dark', setTheme, toggleTheme }
}
