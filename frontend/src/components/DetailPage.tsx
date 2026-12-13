import { useEffect, useRef, useState } from 'react'
import { AlertCircle, ArrowLeft, Check, Copy, Heart, ListOrdered, Loader2, MapPin, MessageCircle, ShoppingBasket } from 'lucide-react'
import { api, type ContextRecipeInfo, type RecipeDetail } from '../api'
import { copyText } from '../clipboard'
import { useFavorites } from '../favorites'
import RecipeImage from './RecipeImage'

export default function DetailPage({
  id,
  back,
  backLabel,
  askAbout,
}: {
  id: number
  back: () => void
  backLabel: string
  askAbout: (r: ContextRecipeInfo) => void
}) {
  const [recipe, setRecipe] = useState<RecipeDetail | null>(null)
  const [error, setError] = useState(false)
  const [checked, setChecked] = useState<Record<number, boolean>>({})
  const [copyState, setCopyState] = useState<'idle' | 'copied' | 'error'>('idle')
  const [copyStepsState, setCopyStepsState] = useState<'idle' | 'copied' | 'error'>('idle')
  const copyIngTimer = useRef<number | null>(null)
  const copyStepsTimer = useRef<number | null>(null)
  const { isFavorite, toggleFavorite } = useFavorites()

  useEffect(() => {
    return () => {
      if (copyIngTimer.current !== null) window.clearTimeout(copyIngTimer.current)
      if (copyStepsTimer.current !== null) window.clearTimeout(copyStepsTimer.current)
    }
  }, [])

  useEffect(() => {
    setRecipe(null)
    setError(false)
    setChecked({})
    setCopyState('idle')
    setCopyStepsState('idle')
    api.recipe(id).then(setRecipe).catch(() => setError(true))
  }, [id])

  const backBtn = (
    <button
      type="button"
      onClick={back}
      className="mb-6 flex items-center gap-2 rounded-xl border border-[#ddd6c0] bg-white px-3.5 py-2 text-sm font-medium text-[#355240] shadow-sm transition hover:bg-[#eef2e2] md:mb-5 md:px-4 md:py-2.5"
    >
      <ArrowLeft size={16} /> {backLabel}
    </button>
  )
  const shell = 'mx-auto max-w-[28rem] px-6 pt-8 pb-10 sm:max-w-xl md:max-w-5xl md:px-10 md:py-8'
  if (error) {
    return (
      <div className={shell}>
        {backBtn}
        <p className="text-[#7a8a7a]">Resep tidak bisa dimuat. Pastikan backend sedang berjalan.</p>
      </div>
    )
  }
  if (!recipe) {
    return (
      <div className={shell}>
        {backBtn}
        <div className="flex items-center gap-2 text-[#7a8a7a]">
          <Loader2 className="animate-spin" size={18} /> Memuat resep...
        </div>
      </div>
    )
  }

  const copyIngredients = async () => {
    if (copyIngTimer.current !== null) window.clearTimeout(copyIngTimer.current)
    const text = `${recipe.name} (${recipe.country})\n\nBahan-bahan:\n${recipe.ingredients.map((i) => `- ${i.text}`).join('\n')}`
    const ok = await copyText(text)
    setCopyState(ok ? 'copied' : 'error')
    copyIngTimer.current = window.setTimeout(() => setCopyState('idle'), 2000)
  }

  const copySteps = async () => {
    if (copyStepsTimer.current !== null) window.clearTimeout(copyStepsTimer.current)
    const text = `CARA MEMBUAT\n\n${recipe.steps.map((s, i) => `${i + 1}. ${s}`).join('\n')}`
    const ok = await copyText(text)
    setCopyStepsState(ok ? 'copied' : 'error')
    copyStepsTimer.current = window.setTimeout(() => setCopyStepsState('idle'), 2000)
  }

  const fav = isFavorite(recipe.id)

  return (
    <div className={shell}>
      {backBtn}
      <RecipeImage
        key={recipe.id}
        recipe={recipe}
        className="h-40 w-full rounded-2xl shadow-[0_8px_30px_rgba(47,74,56,0.15)] sm:h-56 md:h-64 md:rounded-3xl"
        emojiClassName="text-7xl md:text-8xl"
      />
      {recipe.image_url && (
        <p className="mt-2 text-[11px] leading-snug text-[#8a9a8a]">
          {recipe.image_credit}
          {recipe.image_source_url && (
            <>
              {' · '}
              <a href={recipe.image_source_url} target="_blank" rel="noopener noreferrer" className="underline hover:text-[#4a6352]">
                sumber
              </a>
            </>
          )}
          {!recipe.image_verified && ' · Foto belum diverifikasi, mungkin tidak persis sama dengan hidangannya.'}
        </p>
      )}
      <div className="mt-7 flex flex-col gap-5 md:mt-7 md:flex-row md:items-end md:justify-between">
        <div>
          <div className="flex items-center gap-1.5 text-sm font-medium text-[#6f8a6f]">
            <MapPin size={15} /> {recipe.country} · {recipe.region}
          </div>
          <h1 className="mt-1 font-display text-[1.65rem] leading-tight font-medium tracking-tight md:text-4xl">{recipe.name}</h1>
        </div>
        <div className="flex shrink-0 flex-wrap gap-2 text-sm font-medium">
          <span className="flex items-center gap-1.5 rounded-full bg-[#dfe7cf] px-3.5 py-2">
            <ShoppingBasket size={15} />
            {recipe.ingredients.length} bahan
          </span>
          <span className="flex items-center gap-1.5 rounded-full bg-[#dfe7cf] px-3.5 py-2">
            <ListOrdered size={15} />
            {recipe.steps.length} langkah
          </span>
          <button
            type="button"
            onClick={() => toggleFavorite(recipe)}
            aria-label={fav ? `Hapus ${recipe.name} dari favorit` : `Simpan ${recipe.name} ke favorit`}
            aria-pressed={fav}
            className={`flex items-center gap-1.5 rounded-full border px-3.5 py-2 transition ${
              fav
                ? 'border-[#e6b8b8] bg-[#fdf0f0] text-[#b43c3c] hover:bg-[#fae3e3]'
                : 'border-[#ddd6c0] bg-white text-[#355240] hover:bg-[#eef2e2]'
            }`}
          >
            <Heart size={15} className={fav ? 'fill-current' : ''} />
            <span>{fav ? 'Tersimpan' : 'Favorit'}</span>
          </button>
          <button
            type="button"
            onClick={() =>
              askAbout({
                id: recipe.id,
                name: recipe.name,
                emoji: recipe.emoji,
                hue: recipe.hue,
                image_url: recipe.image_url,
              })
            }
            className="flex items-center gap-1.5 rounded-full bg-[#2f4a38] px-3.5 py-2 text-white transition hover:bg-[#233a2c]"
          >
            <MessageCircle size={15} />
            Tanya RecipeMate
          </button>
        </div>
      </div>
      <div className="mt-9 grid grid-cols-1 gap-6 pb-6 md:mt-8 md:grid-cols-5 md:gap-6 md:pb-10">
        <section className="w-full self-start rounded-2xl border border-[#e8e2d2] bg-white p-5 shadow-[0_2px_12px_rgba(47,74,56,0.06)] md:col-span-2 md:rounded-3xl md:p-6">
          <div className="mb-4 flex items-center justify-between gap-2">
            <h2 className="text-lg font-semibold">Bahan-bahan</h2>
            <button
              type="button"
              onClick={copyIngredients}
              className="inline-flex items-center gap-1 rounded-lg border border-[#e3dcc8] px-2.5 py-1 text-xs font-medium text-[#4a6352] transition hover:bg-[#eef2e2]"
            >
              {copyState === 'copied' ? <Check size={13} /> : <Copy size={13} />}
              <span>{copyState === 'copied' ? 'Tersalin' : copyState === 'error' ? 'Gagal menyalin' : 'Salin'}</span>
            </button>
          </div>
          <ul className="space-y-3">
            {recipe.ingredients.map((i, n) => {
              const isChecked = !!checked[n]
              return (
                <li key={n}>
                  <button
                    type="button"
                    onClick={() => setChecked((c) => ({ ...c, [n]: !c[n] }))}
                    className="flex w-full items-start gap-3 text-left text-[15px] transition"
                  >
                    <span className={`mt-2 size-2 shrink-0 rounded-full ${i.role === 'utama' ? 'bg-[#2f4a38]' : 'bg-[#8aa58a]'}`} />
                    <span className={isChecked ? 'line-through text-[#9aa49a]' : ''}>
                      {i.text}
                      {i.optional && <span className="ml-1 text-xs text-[#8a9a8a]">(opsional)</span>}
                    </span>
                  </button>
                </li>
              )
            })}
          </ul>
          <p className="mt-4 flex items-center gap-2 text-xs text-[#8a9a8a]">
            <span className="size-2 rounded-full bg-[#2f4a38]" /> bahan utama <span className="ml-2 size-2 rounded-full bg-[#8aa58a]" /> bahan tambahan
          </p>
        </section>
        <section className="rounded-2xl border border-[#e8e2d2] bg-white p-5 shadow-[0_2px_12px_rgba(47,74,56,0.06)] md:col-span-3 md:rounded-3xl md:p-6">
          <div className="mb-4 flex items-center justify-between gap-2">
            <h2 className="text-lg font-semibold">Cara membuat</h2>
            <button
              type="button"
              onClick={copySteps}
              aria-label="Salin langkah pembuatan"
              className="inline-flex items-center gap-1 rounded-lg border border-[#e3dcc8] px-2.5 py-1 text-xs font-medium text-[#4a6352] transition hover:bg-[#eef2e2]"
            >
              {copyStepsState === 'copied' ? (
                <>
                  <Check size={13} className="text-[#2f4a38]" />
                  <span>Berhasil disalin!</span>
                </>
              ) : copyStepsState === 'error' ? (
                <>
                  <AlertCircle size={13} className="text-[#a03c2f]" />
                  <span className="text-[#a03c2f]">Gagal menyalin</span>
                </>
              ) : (
                <>
                  <Copy size={13} />
                  <span>Salin</span>
                </>
              )}
            </button>
          </div>
          <ol className="space-y-5">
            {recipe.steps.map((s, i) => (
              <li key={i} className="flex gap-3 md:gap-4">
                <span className="flex size-8 shrink-0 items-center justify-center rounded-full bg-[#2f4a38] text-sm font-semibold text-white">
                  {i + 1}
                </span>
                <p className="pt-1 text-[15px] leading-relaxed">{s}</p>
              </li>
            ))}
          </ol>
        </section>
      </div>
    </div>
  )
}
