import { useState } from 'react'
import { Clock3, ImageOff, Users } from 'lucide-react'
import type { GeneratedRecipeData } from '../api'

export default function GeneratedRecipeCard({ recipe }: { recipe: GeneratedRecipeData }) {
  const [available, setAvailable] = useState(recipe.ingredients.map((item) => item.available))

  return (
    <article className="overflow-hidden rounded-2xl border border-[#e8e2d2] bg-white shadow-[0_3px_16px_rgba(47,74,56,0.08)]">
      {recipe.image_url ? (
        <img src={recipe.image_url} alt={recipe.name} className="h-40 w-full object-cover sm:h-48" loading="lazy" />
      ) : (
        <div className="flex h-32 items-center justify-center gap-2 bg-gradient-to-br from-[#eef2e2] to-[#e9dfc9] text-sm text-[#667b68] sm:h-40">
          <ImageOff size={18} aria-hidden />
          <span>Foto resep belum tersedia</span>
        </div>
      )}
      <div className="space-y-4 p-4 sm:p-5">
        <div>
          <h3 className="text-lg font-semibold leading-snug text-[#1f3a2a]">{recipe.name}</h3>
          <p className="mt-1 text-sm leading-relaxed text-[#5f7364]">{recipe.description}</p>
          <div className="mt-3 flex flex-wrap gap-2 text-xs font-medium text-[#496451]">
            <span className="inline-flex items-center gap-1 rounded-full bg-[#eef2e2] px-2.5 py-1">
              <Clock3 size={13} /> ±{recipe.time_minutes} menit
            </span>
            <span className="inline-flex items-center gap-1 rounded-full bg-[#eef2e2] px-2.5 py-1">
              <Users size={13} /> {recipe.servings} porsi
            </span>
          </div>
        </div>

        <section>
          <h4 className="mb-2 text-sm font-semibold text-[#294332]">Bahan dan ketersediaan</h4>
          <ul className="space-y-2">
            {recipe.ingredients.map((item, index) => {
              const label = [item.quantity, item.unit, item.name].filter(Boolean).join(' ')
              const have = available[index]
              return (
                <li key={`${item.name}-${index}`}>
                  <button
                    type="button"
                    aria-pressed={have}
                    onClick={() => setAvailable((current) => current.map((value, i) => (i === index ? !value : value)))}
                    className={`flex w-full items-center justify-between gap-3 rounded-xl border px-3 py-2 text-left text-sm transition ${
                      have
                        ? 'border-[#a9c8a9] bg-[#edf7ed] text-[#245b32] hover:bg-[#e2f1e2]'
                        : 'border-[#e2b5ae] bg-[#fff0ee] text-[#9b3e34] hover:bg-[#fde5e1]'
                    }`}
                  >
                    <span className="min-w-0">
                      {label}
                      {item.optional && <span className="ml-1 text-xs opacity-75">(opsional)</span>}
                    </span>
                    <span className="shrink-0 text-xs font-semibold">{have ? 'Sudah ada' : 'Belum ada'}</span>
                  </button>
                </li>
              )
            })}
          </ul>
          <p className="mt-2 text-xs text-[#7a8a7a]">Tekan status bahan untuk mengubah ketersediaannya.</p>
        </section>

        <section>
          <h4 className="mb-2 text-sm font-semibold text-[#294332]">Cara membuat</h4>
          <ol className="space-y-2.5">
            {recipe.steps.map((step, index) => (
              <li key={index} className="flex gap-2.5 text-sm leading-relaxed text-[#405747]">
                <span className="flex size-6 shrink-0 items-center justify-center rounded-full bg-[#2f4a38] text-xs font-semibold text-white">
                  {index + 1}
                </span>
                <span>{step}</span>
              </li>
            ))}
          </ol>
        </section>
      </div>
    </article>
  )
}
