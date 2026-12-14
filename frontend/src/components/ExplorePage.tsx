import { useEffect, useRef, useState } from 'react'
import { Loader2, Search, SearchX, X } from 'lucide-react'
import { api, type RecipeCardData } from '../api'
import RecipeCard from './RecipeCard'

const sel =
  'w-full rounded-xl border border-[#ddd6c0] bg-white px-4 py-2.5 text-base md:w-auto md:text-sm font-medium outline-none focus:border-[#6f8a6f]'
const SIZE = 24

type ExploreCache = {
  q: string
  country: string
  countries: string[]
  items: RecipeCardData[]
  total: number
  page: number
}

let exploreCache: ExploreCache | null = null

export default function ExplorePage({
  open,
  onResetScroll,
}: {
  open: (id: number) => void
  onResetScroll?: () => void
}) {
  const [q, setQ] = useState(() => exploreCache?.q ?? '')
  const [country, setCountry] = useState(() => exploreCache?.country ?? '')
  const [countries, setCountries] = useState<string[]>(() => exploreCache?.countries ?? [])
  const [items, setItems] = useState<RecipeCardData[]>(() => exploreCache?.items ?? [])
  const [total, setTotal] = useState(() => exploreCache?.total ?? 0)
  const [page, setPage] = useState(() => exploreCache?.page ?? 1)
  const [loading, setLoading] = useState(() => !(exploreCache && exploreCache.items.length > 0))
  const [error, setError] = useState(false)
  const seq = useRef(0)

  useEffect(() => {
    if (countries.length > 0) return
    api
      .countries()
      .then((list) => {
        setCountries(list)
        if (exploreCache) exploreCache = { ...exploreCache, countries: list }
      })
      .catch(() => {})
  }, [countries.length])

  // pencarian ke backend dengan debounce, hasil lama diabaikan bila ada permintaan baru
  useEffect(() => {
    if (exploreCache && exploreCache.q === q && exploreCache.country === country && exploreCache.page === page && exploreCache.items.length > 0) {
      setLoading(false)
      return
    }
    const id = ++seq.current
    setLoading(true)
    const t = setTimeout(
      () => {
        api
          .recipes(q, country, page, SIZE)
          .then((r) => {
            if (id !== seq.current) return
            setItems((prev) => {
              const nextItems = page === 1 ? r.items : [...prev, ...r.items]
              exploreCache = {
                q,
                country,
                countries,
                items: nextItems,
                total: r.total,
                page,
              }
              return nextItems
            })
            setTotal(r.total)
            setError(false)
          })
          .catch(() => id === seq.current && setError(true))
          .finally(() => id === seq.current && setLoading(false))
      },
      page === 1 ? 260 : 0,
    )
    return () => clearTimeout(t)
  }, [q, country, page]) // eslint-disable-line react-hooks/exhaustive-deps

  const changeQ = (v: string) => {
    exploreCache = null
    onResetScroll?.()
    setPage(1)
    setQ(v)
  }
  const changeCountry = (v: string) => {
    exploreCache = null
    onResetScroll?.()
    setPage(1)
    setCountry(v)
  }
  const resetFilters = () => {
    exploreCache = null
    onResetScroll?.()
    setPage(1)
    setQ('')
    setCountry('')
  }

  return (
    <div className="mx-auto max-w-[28rem] px-6 pt-8 pb-10 sm:max-w-xl md:max-w-6xl md:px-10 md:py-8">
      <h1 className="font-display text-[1.65rem] leading-tight font-medium tracking-tight md:text-4xl">Jelajah Resep</h1>
      <p className="mt-2 text-[#5f7364]">Telusuri 1.000 masakan dari dapur di seluruh dunia.</p>
      <div className="mt-7 flex flex-col gap-3.5 md:mt-6 md:flex-row md:gap-3">
        <div className="flex min-w-0 flex-1 items-center gap-3 rounded-xl border border-[#ddd6c0] bg-white px-4 focus-within:border-[#6f8a6f]">
          <Search size={18} className="shrink-0 text-[#8a9a8a]" />
          <input
            value={q}
            onChange={(e) => changeQ(e.target.value)}
            placeholder="Cari nama resep atau bahan"
            className="w-full min-w-0 bg-transparent py-2.5 text-base outline-none"
          />
          {q && (
            <button type="button" onClick={() => changeQ('')} aria-label="Hapus pencarian" className="rounded-md p-1 text-[#7a8a7a] hover:bg-[#eef2e2]">
              <X size={16} />
            </button>
          )}
        </div>
        <select value={country} onChange={(e) => changeCountry(e.target.value)} className={sel} aria-label="Negara">
          <option value="">Semua negara</option>
          {countries.map((c) => (
            <option key={c} value={c}>
              {c}
            </option>
          ))}
        </select>
      </div>
      <div className="mt-7 flex items-center gap-3 text-sm text-[#7a8a7a] md:mt-5">
        <span>{loading && page === 1 ? 'Memuat resep...' : `${total} resep`}</span>
        {(q || country) && (
          <button type="button" onClick={resetFilters} className="text-xs font-medium text-[#355240] underline underline-offset-2 hover:text-[#233a2c]">
            Reset filter
          </button>
        )}
      </div>
      {error ? (
        <div className="mt-16 flex flex-col items-center gap-2 text-[#7a8a7a]">
          <SearchX size={36} />
          <p>Gagal memuat resep. Pastikan backend sedang berjalan.</p>
        </div>
      ) : loading && page === 1 ? (
        <div className="mt-4 grid grid-cols-1 gap-5 min-[560px]:grid-cols-2 md:gap-6 lg:grid-cols-3 xl:grid-cols-4">
          {Array.from({ length: 8 }).map((_, idx) => (
            <div key={idx} className="h-64 animate-pulse rounded-2xl border border-[#e8e2d2] bg-white/70" />
          ))}
        </div>
      ) : items.length ? (
        <>
          <div className="mt-3 grid grid-cols-1 gap-5 pb-6 min-[560px]:grid-cols-2 md:gap-6 lg:grid-cols-3 xl:grid-cols-4">
            {items.map((r) => (
              <RecipeCard key={r.id} recipe={r} onOpen={open} />
            ))}
          </div>
          {items.length < total && (
            <div className="flex justify-center pb-10">
              <button
                type="button"
                onClick={() => setPage((p) => p + 1)}
                disabled={loading}
                className="flex items-center gap-2 rounded-xl border border-[#ddd6c0] bg-white px-5 py-2.5 text-sm font-medium text-[#355240] shadow-sm transition hover:bg-[#eef2e2] disabled:opacity-60"
              >
                {loading && <Loader2 size={15} className="animate-spin" />} Muat lebih banyak
              </button>
            </div>
          )}
        </>
      ) : (
        <div className="mt-16 flex flex-col items-center gap-3 text-[#7a8a7a]">
          <SearchX size={36} />
          <p>Tidak ada resep yang cocok dengan filter kamu.</p>
          {(q || country) && (
            <button
              type="button"
              onClick={resetFilters}
              className="rounded-xl border border-[#ddd6c0] bg-white px-4 py-2 text-sm font-medium text-[#355240] hover:bg-[#eef2e2]"
            >
              Tampilkan semua resep
            </button>
          )}
        </div>
      )}
    </div>
  )
}
