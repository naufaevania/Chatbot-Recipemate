import { Heart, ListOrdered, MapPin, ShoppingBasket, Trash2 } from 'lucide-react'
import type { RecipeCardData } from '../api'
import { useFavorites } from '../favorites'
import RecipeImage from './RecipeImage'

// Foto dari backend (/api/images/...). Resep tanpa foto memakai gradien warna per negara + emoji (lihat RecipeImage).

export default function RecipeCard({
  recipe,
  onOpen,
  compact,
  showRemoveFavorite = false,
}: {
  recipe: RecipeCardData
  onOpen: (id: number) => void
  compact?: boolean
  showRemoveFavorite?: boolean
}) {
  const pct = recipe.score != null ? Math.round(recipe.score * 100) : null
  const { isFavorite, toggleFavorite, removeFavorite } = useFavorites()
  const fav = isFavorite(recipe.id)

  const handleFavorite = (e: React.MouseEvent<HTMLButtonElement>) => {
    e.stopPropagation()
    toggleFavorite(recipe)
  }

  return (
    <div
      role="button"
      tabIndex={0}
      onClick={() => onOpen(recipe.id)}
      onKeyDown={(e) => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault()
          onOpen(recipe.id)
        }
      }}
      className={`group relative flex cursor-pointer ${compact ? 'flex-row min-[480px]:flex-col' : 'flex-col'} overflow-hidden rounded-2xl border border-[#e8e2d2] bg-white text-left shadow-[0_2px_12px_rgba(47,74,56,0.06)] transition hover:-translate-y-0.5 hover:shadow-[0_10px_28px_rgba(47,74,56,0.14)]`}
    >
      <RecipeImage
        recipe={recipe}
        className={compact ? 'w-24 shrink-0 min-[480px]:h-32 min-[480px]:w-auto' : 'h-40 md:h-48'}
        emojiClassName={`${compact ? 'text-4xl min-[480px]:text-5xl' : 'text-6xl'} transition duration-500 group-hover:scale-110`}
      >
        <button
          type="button"
          onClick={handleFavorite}
          aria-label={fav ? `Hapus ${recipe.name} dari favorit` : `Simpan ${recipe.name} ke favorit`}
          aria-pressed={fav}
          title={fav ? 'Hapus dari Favorit' : 'Simpan ke Favorit'}
          className={`absolute top-2 left-2 z-10 flex size-8 items-center justify-center rounded-full shadow-sm backdrop-blur-xs transition ${
            fav
              ? 'bg-white/95 text-[#c84b4b] hover:bg-white'
              : 'bg-white/85 text-[#355240] hover:bg-white hover:text-[#c84b4b]'
          }`}
        >
          <Heart size={16} className={fav ? 'fill-current' : ''} />
        </button>
        {pct !== null && (
          <span className="absolute top-2 right-2 rounded-full bg-white/90 px-2 py-0.5 text-[11px] font-semibold text-[#2f4a38] shadow-sm">{pct}% cocok</span>
        )}
      </RecipeImage>
      <div className="flex min-w-0 flex-1 flex-col justify-center gap-1 p-3 md:gap-1.5 md:p-4">
        <div className="flex items-center gap-1.5 text-xs font-medium text-[#6f8a6f]">
          <MapPin size={13} /> {recipe.country}
          <span className="ml-auto flex items-center gap-1 text-[#8a8a7a]"><ListOrdered size={13} />{recipe.n_steps} langkah</span>
        </div>
        <h3 className="font-semibold leading-snug text-[#1f3a2a]">{recipe.name}</h3>
        {recipe.matched && recipe.matched.length > 0 ? (
          <p className="line-clamp-2 text-xs text-[#5f7364]"><span className="font-medium text-[#2f4a38]">Cocok:</span> {recipe.matched.slice(0, 4).join(', ')}</p>
        ) : (
          !compact && <p className="flex items-center gap-1.5 text-sm text-[#6b6f63]"><ShoppingBasket size={14} /> {recipe.n_ingredients} bahan</p>
        )}
        {recipe.missing_main && recipe.missing_main.length > 0 && (
          <p className="line-clamp-1 text-xs text-[#a0705a]">Belum ada: {recipe.missing_main.slice(0, 3).join(', ')}</p>
        )}
        {!compact && recipe.optional_ingredients && recipe.optional_ingredients.length > 0 && (
          <p className="line-clamp-1 text-[11px] text-[#7c8379]">Opsional: {recipe.optional_ingredients.slice(0, 2).join(', ')}</p>
        )}
        {recipe.dietary_status === 'terverifikasi' && (
          <span className="mt-0.5 inline-flex w-fit items-center rounded-full bg-[#e6f3ea] px-2 py-0.5 text-[11px] font-medium text-[#245937]">
            ✓ Bahan diperiksa{recipe.checked_ingredients ? ` (${recipe.checked_ingredients})` : ''}
          </span>
        )}
        {recipe.dietary_status === 'belum_terverifikasi' && (
          <span
            title={recipe.dietary_notes?.join(' ') || 'Ada bahan olahan/saus yang perlu dicek labelnya'}
            className="mt-0.5 inline-flex w-fit items-center rounded-full bg-[#fef3db] px-2 py-0.5 text-[11px] font-medium text-[#8a5311]"
          >
            ⚠ Belum terverifikasi (cek label saus/olahan)
          </span>
        )}
        {showRemoveFavorite && (
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation()
              removeFavorite(recipe.id)
            }}
            className="mt-1 inline-flex w-fit items-center gap-1 rounded-lg px-2 py-1 text-xs font-medium text-[#a05245] transition hover:bg-[#fbeee9]"
          >
            <Trash2 size={13} /> Hapus dari Favorit
          </button>
        )}
      </div>
    </div>
  )
}
