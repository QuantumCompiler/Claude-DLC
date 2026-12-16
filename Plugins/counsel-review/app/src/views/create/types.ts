import type { AttachItem } from '../routines/types'

export interface ChatLine { who: 'you' | 'creator' | 'note'; text: string; attached?: string[] }

/** What the mod writes into the state for the Create chat (src/creator.ts, PageState). */
export interface Chat {
  lines?: ChatLine[]
  choices?: { question?: string; options: string[] } | null
  checklist?: { question?: string; options: { label: string; detail?: string }[] } | null
  proposal?: { lines: string[] } | null
  busy?: boolean
  saved?: boolean
  savedText?: string
  closed?: boolean
}

export interface ModState { chat?: Chat | null; nav?: { seq?: number; view?: string } }

/** Kept outside the view, so picks, the checklist key and attachments survive leaving it and coming back. */
export const store: {
  picked: Record<string, boolean>
  checklistKey: string
  userResized: boolean
  attach: AttachItem[]
} = { picked: {}, checklistKey: '', userResized: false, attach: [] }
