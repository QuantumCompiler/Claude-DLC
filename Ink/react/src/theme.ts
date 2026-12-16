import { useEffect, useState } from 'react'

export type Theme = 'system' | 'light' | 'dark'

/** The page's theme: follows the system unless set; kept in localStorage under `ink-theme`. */
export function useTheme(): [Theme, (t: Theme) => void] {
  const [theme, setTheme] = useState<Theme>(() => (localStorage.getItem('ink-theme') as Theme | null) ?? 'system')
  useEffect(() => {
    const root = document.documentElement
    if (theme === 'system') root.removeAttribute('data-theme')
    else root.setAttribute('data-theme', theme)
    localStorage.setItem('ink-theme', theme)
  }, [theme])
  // another page of the same origin changed it: the hub and its frames follow each other
  useEffect(() => {
    const on = (e: StorageEvent) => { if (e.key === 'ink-theme' && e.newValue) setTheme(e.newValue as Theme) }
    window.addEventListener('storage', on)
    return () => window.removeEventListener('storage', on)
  }, [])
  return [theme, setTheme]
}
