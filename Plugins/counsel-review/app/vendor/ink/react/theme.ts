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
  return [theme, setTheme]
}
