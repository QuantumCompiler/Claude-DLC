/** A few line icons Ink's components need, drawn inline (nothing is fetched). 16 px, currentColor. */
const PATHS = {
  search: 'M11 11l3.5 3.5M12.5 7a5.5 5.5 0 11-11 0 5.5 5.5 0 0111 0z',
  close: 'M4 4l8 8M12 4l-8 8',
  check: 'M3 8.5l3 3 7-7',
  chevron: 'M6 4l4 4-4 4',
  plus: 'M8 3v10M3 8h10',
  info: 'M8 7v4M8 5h.01M14.5 8a6.5 6.5 0 11-13 0 6.5 6.5 0 0113 0z',
  alert: 'M8 5v4M8 11h.01M7.1 2.5L1.6 12.2A1 1 0 002.5 13.7h11a1 1 0 00.9-1.5L8.9 2.5a1 1 0 00-1.8 0z',
  home: 'M2.5 7.5L8 3l5.5 4.5V13a.5.5 0 01-.5.5H10V10H6v3.5H3a.5.5 0 01-.5-.5z',
  list: 'M5.5 4h8M5.5 8h8M5.5 12h8M2.5 4h.01M2.5 8h.01M2.5 12h.01',
  gear: 'M8 10a2 2 0 100-4 2 2 0 000 4zM13 8a5 5 0 00-.1-1l1.3-1-1.3-2.2-1.5.6a5 5 0 00-1.7-1L9.5 1.8h-3l-.2 1.6a5 5 0 00-1.7 1l-1.5-.6L1.8 6l1.3 1a5 5 0 000 2l-1.3 1 1.3 2.2 1.5-.6a5 5 0 001.7 1l.2 1.6h3l.2-1.6a5 5 0 001.7-1l1.5.6 1.3-2.2-1.3-1c.1-.3.1-.7.1-1z',
  chart: 'M2.5 13.5h11M4.5 11V8M8 11V4.5M11.5 11V6.5',
  doc: 'M4 1.5h5.5L13 5v8.5a1 1 0 01-1 1H4a1 1 0 01-1-1v-11a1 1 0 011-1zM9.5 1.5V5H13M5.5 9.5l1.7 1.7 3.3-3.4',
  bolt: 'M9 1.5L3.5 9H8l-1 5.5L12.5 7H8z',
  sliders: 'M2.5 4.5h6M11.5 4.5h2M8.5 3v3M2.5 11.5h2M7.5 11.5h6M4.5 10v3',
  sparkle: 'M7 2l1.3 3.7L12 7l-3.7 1.3L7 12 5.7 8.3 2 7l3.7-1.3zM12.5 10.5v3M11 12h3',
  bag: 'M3 5h10l.8 8.2a.5.5 0 01-.5.6H2.7a.5.5 0 01-.5-.6zM5.5 7V4.5a2.5 2.5 0 015 0V7',
  clip: 'M13 7.5l-5 5a3 3 0 01-4.2-4.2l5-5a2 2 0 012.8 2.8l-5 5a1 1 0 01-1.4-1.4l4.6-4.6',
} as const

export type IconName = keyof typeof PATHS

export function Icon({ name, size = 16, label }: { name: IconName; size?: number; label?: string }) {
  return (
    <svg width={size} height={size} viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth={1.5}
      strokeLinecap="round" strokeLinejoin="round" role={label ? 'img' : undefined} aria-label={label}
      aria-hidden={label ? undefined : true} style={{ flex: 'none' }}>
      <path d={PATHS[name]} />
    </svg>
  )
}
