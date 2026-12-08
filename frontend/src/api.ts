// Klien API untuk backend RecipeMate (FastAPI). Dalam mode dev, /api diteruskan oleh proxy Vite.
export type RecipeCardData = {
  id: number
  name: string
  country: string
  region: string
  n_ingredients: number
  n_steps: number
  matched?: string[]
  missing_main?: string[]
  optional_ingredients?: string[]
  score?: number | null
  emoji: string
  hue: number
  dietary_status?: 'terverifikasi' | 'belum_terverifikasi' | string | null
  dietary_notes?: string[]
  checked_ingredients?: number | null
  image_url?: string | null
  image_credit?: string | null
  image_source_url?: string | null
  image_verified?: boolean
}
export type IngredientLine = { text: string; ingredient: string; role: 'utama' | 'tambahan'; optional: boolean; garnish: boolean }
export type RecipeDetail = RecipeCardData & { ingredients: IngredientLine[]; steps: string[] }
export type Msg = {
  role: 'user' | 'ai'
  text: string
  picks?: RecipeCardData[]
  error?: boolean
  retryText?: string
  quick?: string[]
  animate?: boolean
  usedGemini?: boolean
  answerBy?: string
  fallbackReason?: string | null
}
export type ChatReply = {
  session_id: string
  intent: string
  reply: string
  picks: RecipeCardData[]
  entities: Record<string, unknown>
  used_gemini: boolean
  answer_by: string
  fallback_reason?: string | null
  quick_replies: string[]
  focus_recipe?: RecipeCardData | null
  active_restrictions?: Record<string, string[]>
}
export type SessionItem = { id: string; title: string; updated: number; n: number }
export type HealthInfo = {
  status: string
  gemini_enabled: boolean
  gemini_model: string | null
  gemini_last_error?: string | null
  gemini_reason?: string | null
  n_recipes: number
  intents: string[]
}

const BASE = (import.meta.env.VITE_API_URL as string | undefined) ?? ''

// URL gambar dari backend berupa path relatif (/api/images/...); tambahkan BASE bila API berada di domain lain.
export const imgSrc = (u: string) => `${BASE}${u}`

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, { headers: { 'Content-Type': 'application/json' }, ...init })
  if (!res.ok) {
    let detail = `HTTP ${res.status}`
    try {
      const body = await res.json()
      if (body?.detail) detail = String(body.detail)
    } catch {
      // ignore non-json error body
    }
    throw new Error(detail)
  }
  return res.json() as Promise<T>
}

export const api = {
  health: () => req<HealthInfo>('/api/health'),
  chat: (message: string, sessionId: string | null, focusRecipeId: number | null) =>
    req<ChatReply>('/api/chat', { method: 'POST', body: JSON.stringify({ message, session_id: sessionId, focus_recipe_id: focusRecipeId }) }),
  regenerate: (sessionId: string) =>
    req<ChatReply>('/api/chat/regenerate', { method: 'POST', body: JSON.stringify({ session_id: sessionId }) }),
  recipes: (q: string, country: string, page: number, size = 24) =>
    req<{ total: number; page: number; size: number; items: RecipeCardData[] }>(
      `/api/recipes?${new URLSearchParams({ q, country, page: String(page), size: String(size) })}`,
    ),
  recipe: (id: number) => req<RecipeDetail>(`/api/recipes/${id}`),
  countries: () => req<string[]>('/api/countries'),
  sessions: () => req<SessionItem[]>('/api/sessions'),
  session: (id: string) =>
    req<{
      session_id: string
      focus_recipe?: RecipeCardData | null
      messages: {
        role: 'user' | 'ai'
        text: string
        picks: RecipeCardData[]
        used_gemini?: boolean
        answer_by?: string
        fallback_reason?: string | null
        quick_replies?: string[]
      }[]
    }>(`/api/sessions/${id}`),
  deleteSession: (id: string) => req<{ deleted: string }>(`/api/sessions/${id}`, { method: 'DELETE' }),
}
