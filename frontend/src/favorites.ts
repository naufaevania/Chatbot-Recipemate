import { useCallback, useEffect, useSyncExternalStore } from 'react'
import type { RecipeCardData } from './api'

export const FAVORITES_STORAGE_KEY = 'recipemate_favorites'

const listeners = new Set<() => void>()
let cachedRaw: string | null | undefined
let cachedSnapshot: RecipeCardData[] = []

/** Pertahankan field kanonis resep agar konsisten di Jelajah Resep & Favorit tanpa sisa skor/filter chat. */
export function normalizeFavoriteRecipe(recipe: RecipeCardData): RecipeCardData {
  return {
    id: recipe.id,
    name: recipe.name,
    country: recipe.country,
    region: recipe.region,
    n_ingredients: recipe.n_ingredients,
    n_steps: recipe.n_steps,
    emoji: recipe.emoji,
    hue: recipe.hue,
    image_url: recipe.image_url ?? null,
    image_credit: recipe.image_credit ?? null,
    image_source_url: recipe.image_source_url ?? null,
    image_verified: Boolean(recipe.image_verified),
  }
}

function parseFavorites(raw: string | null): RecipeCardData[] {
  if (!raw) return []
  try {
    const parsed = JSON.parse(raw)
    if (!Array.isArray(parsed)) return []
    const seen = new Set<number>()
    const clean: RecipeCardData[] = []
    for (const item of parsed) {
      if (!item || typeof item !== 'object' || typeof item.id !== 'number' || typeof item.name !== 'string') continue
      if (seen.has(item.id)) continue
      seen.add(item.id)
      clean.push(normalizeFavoriteRecipe(item as RecipeCardData))
    }
    return clean
  } catch {
    return []
  }
}

function readSnapshot(): RecipeCardData[] {
  if (typeof window === 'undefined' || !window.localStorage) return cachedSnapshot
  const raw = window.localStorage.getItem(FAVORITES_STORAGE_KEY)
  if (raw !== cachedRaw) {
    cachedRaw = raw
    cachedSnapshot = parseFavorites(raw)
  }
  return cachedSnapshot
}

function writeFavorites(items: RecipeCardData[]): void {
  const deduped: RecipeCardData[] = []
  const seen = new Set<number>()
  for (const item of items) {
    if (seen.has(item.id)) continue
    seen.add(item.id)
    deduped.push(normalizeFavoriteRecipe(item))
  }
  const serialized = JSON.stringify(deduped)
  cachedRaw = serialized
  cachedSnapshot = deduped
  if (typeof window !== 'undefined' && window.localStorage) {
    window.localStorage.setItem(FAVORITES_STORAGE_KEY, serialized)
  }
  listeners.forEach((fn) => fn())
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

export function loadFavorites(): RecipeCardData[] {
  return readSnapshot()
}

export function isFavoriteRecipe(id: number): boolean {
  return readSnapshot().some((item) => item.id === id)
}

export function addFavoriteRecipe(recipe: RecipeCardData): RecipeCardData[] {
  const current = readSnapshot()
  if (current.some((item) => item.id === recipe.id)) return current
  const next = [normalizeFavoriteRecipe(recipe), ...current]
  writeFavorites(next)
  return next
}

export function removeFavoriteRecipe(id: number): RecipeCardData[] {
  const current = readSnapshot()
  if (!current.some((item) => item.id === id)) return current
  const next = current.filter((item) => item.id !== id)
  writeFavorites(next)
  return next
}

export function toggleFavoriteRecipe(recipe: RecipeCardData): boolean {
  if (isFavoriteRecipe(recipe.id)) {
    removeFavoriteRecipe(recipe.id)
    return false
  }
  addFavoriteRecipe(recipe)
  return true
}

export function useFavorites() {
  const favorites = useSyncExternalStore(subscribe, readSnapshot, () => [])

  useEffect(() => {
    const onStorage = (e: StorageEvent) => {
      if (e.key === FAVORITES_STORAGE_KEY || e.key === null) {
        cachedRaw = undefined
        readSnapshot()
        listeners.forEach((fn) => fn())
      }
    }
    window.addEventListener('storage', onStorage)
    return () => window.removeEventListener('storage', onStorage)
  }, [])

  const isFavorite = useCallback((id: number) => favorites.some((item) => item.id === id), [favorites])
  const toggleFavorite = useCallback((recipe: RecipeCardData) => toggleFavoriteRecipe(recipe), [])
  const removeFavorite = useCallback((id: number) => removeFavoriteRecipe(id), [])

  return { favorites, isFavorite, toggleFavorite, removeFavorite }
}
