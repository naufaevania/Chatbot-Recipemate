import { Compass, Heart } from 'lucide-react'
import { useFavorites } from '../favorites'
import RecipeCard from './RecipeCard'

export default function FavoritesPage({ open, goExplore }: { open: (id: number) => void; goExplore: () => void }) {
  const { favorites } = useFavorites()

  return (
    <div className="mx-auto max-w-[28rem] px-6 pt-8 pb-10 sm:max-w-xl md:max-w-6xl md:px-10 md:py-8">
      <h1 className="font-display text-[1.65rem] leading-tight font-medium tracking-tight md:text-4xl">Resep Favorit</h1>
      <p className="mt-2 text-[#5f7364]">Kumpulan resep pilihan yang kamu simpan untuk dimasak kapan saja.</p>

      <div className="mt-7 text-sm text-[#7a8a7a] md:mt-5">
        <span>{favorites.length} resep tersimpan</span>
      </div>

      {favorites.length ? (
        <div className="mt-3 grid grid-cols-1 gap-5 pb-6 min-[560px]:grid-cols-2 md:gap-6 lg:grid-cols-3 xl:grid-cols-4">
          {favorites.map((r) => (
            <RecipeCard key={r.id} recipe={r} onOpen={open} showRemoveFavorite />
          ))}
        </div>
      ) : (
        <div className="mt-14 flex flex-col items-center rounded-3xl border border-dashed border-[#dcd5bf] bg-white/75 px-6 py-12 text-center shadow-[0_2px_12px_rgba(47,74,56,0.04)]">
          <div className="flex size-14 items-center justify-center rounded-2xl bg-[#eef2e2] text-[#c84b4b]">
            <Heart size={26} />
          </div>
          <h2 className="mt-4 text-lg font-semibold text-[#25402f]">Belum ada resep favorit</h2>
          <p className="mt-1.5 max-w-md text-sm text-[#5f7364]">
            Belum ada resep favorit. Yuk, temukan resep yang kamu suka dari Jelajah Resep atau rekomendasi chatbot!
          </p>
          <button
            type="button"
            onClick={goExplore}
            className="mt-5 inline-flex items-center gap-2 rounded-xl bg-[#2f4a38] px-4 py-2.5 text-sm font-medium text-white transition hover:bg-[#233a2c]"
          >
            <Compass size={16} />
            Jelajah Resep
          </button>
        </div>
      )}
    </div>
  )
}
