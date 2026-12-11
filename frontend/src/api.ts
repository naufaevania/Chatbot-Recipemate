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
export type GeneratedRecipeIngredient = {
  name: string
  quantity: string
  unit: string
  optional: boolean
  available: boolean
}
export type GeneratedRecipeData = {
  name: string
  description: string
  time_minutes: number
  servings: number
  ingredients: GeneratedRecipeIngredient[]
  steps: string[]
  image_url?: string | null
}
export type IngredientLine = { text: string; ingredient: string; role: 'utama' | 'tambahan'; optional: boolean; garnish: boolean }
export type RecipeDetail = RecipeCardData & { ingredients: IngredientLine[]; steps: string[] }
export type ContextRecipeInfo = {
  id: number
  name: string
  emoji?: string
  hue?: number
  image_url?: string | null
}
export type Msg = {
  role: 'user' | 'ai'
  text: string
  contextRecipe?: ContextRecipeInfo
  picks?: RecipeCardData[]
  error?: boolean
  retryText?: string
  quick?: string[]
  animate?: boolean
  usedGemini?: boolean
  answerBy?: string
  fallbackReason?: string | null
  generatedRecipes?: GeneratedRecipeData[]
}
export type ChatReply = {
  session_id: string
  owner_token: string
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
  generated_recipes: GeneratedRecipeData[]
}
export type SessionItem = { id: string; title: string; updated: number; n: number }
export type HealthInfo = {
  status: string
  gemini_enabled: boolean
  gemini_verified?: boolean
  online_mode_required?: boolean
  gemini_model: string | null
  gemini_last_error?: string | null
  gemini_reason?: string | null
  n_recipes: number
  intents: string[]
}

const rawBase = (import.meta.env.VITE_API_URL as string | undefined)?.trim() ?? ''
const BASE = rawBase.replace(/\/+$/, '')
const OWNER_KEY = 'recipemate_owner'

export function getOwnerToken(): string | null {
  return localStorage.getItem(OWNER_KEY)
}

export function setOwnerToken(token: string): void {
  localStorage.setItem(OWNER_KEY, token)
}

export function clearOwnerToken(): void {
  localStorage.removeItem(OWNER_KEY)
}

// URL gambar dari backend berupa path relatif (/api/images/...); tambahkan BASE bila API berada di domain lain.
export const imgSrc = (u: string) => `${BASE}${u}`

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const ownerToken = getOwnerToken()
  const headers = new Headers(init?.headers)
  headers.set('Content-Type', 'application/json')
  if (ownerToken) headers.set('X-RecipeMate-Owner', ownerToken)
  const res = await fetch(`${BASE}${path}`, { ...init, headers, credentials: 'include' })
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
  chat: (message: string, sessionId: string | null, focusRecipeId: number | null, clearFocus = false) =>
    req<ChatReply>('/api/chat', {
      method: 'POST',
      body: JSON.stringify({
        message,
        session_id: sessionId,
        focus_recipe_id: focusRecipeId,
        clear_focus: clearFocus,
      }),
    }),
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
      explicit_focus_recipe?: RecipeCardData | null
      messages: {
        role: 'user' | 'ai'
        text: string
        context_recipe?: ContextRecipeInfo | null
        picks: RecipeCardData[]
        used_gemini?: boolean
        answer_by?: string
        fallback_reason?: string | null
        quick_replies?: string[]
        generated_recipes?: GeneratedRecipeData[]
      }[]
    }>(`/api/sessions/${id}`),
  deleteSession: (id: string) => req<{ deleted: string }>(`/api/sessions/${id}`, { method: 'DELETE' }),
}
