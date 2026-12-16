export const TOKEN = document.querySelector<HTMLMetaElement>('meta[name=token]')?.content ?? ''

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const r = await fetch(path, { ...init, headers: { 'X-Token': TOKEN, 'Content-Type': 'application/json' } })
  const body = await r.json()
  if (!r.ok) throw new Error(body.error || `status ${r.status}`)
  return body as T
}

export function get<T = any>(path: string): Promise<T> {
  return request<T>(path)
}

export function post<T = any>(path: string, body: unknown): Promise<T> {
  return request<T>(path, { method: 'POST', body: JSON.stringify(body) })
}
