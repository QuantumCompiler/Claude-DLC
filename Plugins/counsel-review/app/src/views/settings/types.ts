/** What `GET /api/settings` answers (settings.describe(), plus the phone's card on the Mac). */
export interface SettingRow {
  key: string
  kind: 'text' | 'list' | 'choice'
  value: string | string[]
  default: string | string[]
  set: boolean
  options: string[] | null
  labels?: Record<string, string>
}

export interface PhoneCard { code: string; up: boolean; urls: string[] }

export interface Described {
  file: string
  settings: SettingRow[]
  phone?: PhoneCard | null
  remote?: boolean
}

/** What `GET /api/tokens` answers for one kind: never the token, only its last four characters. */
export interface TokenCheck {
  ok?: boolean
  login?: string | null
  type?: string | null
  scopes?: string[]
  missing?: string[]
  note?: string | null
  error?: string | null
  expires?: string | null
  at?: number
}

export interface TokenStatus { set: boolean; ends?: string | null; saved_at?: number; check?: TokenCheck | null }

export type TokenKind = 'github' | 'gitlab'
export type TokensAnswer = Record<TokenKind, TokenStatus>

export interface Message { text: string; kind: 'ok' | 'bad' }

export const asText = (v: string | string[] | undefined): string => (Array.isArray(v) ? v.join(', ') : v ?? '')
