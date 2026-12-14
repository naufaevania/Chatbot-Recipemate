import { useEffect, useState } from 'react'
import { Loader2, MessageSquare, RotateCcw, Trash2 } from 'lucide-react'
import { api, type SessionItem } from '../api'

const rel = (ts: number) => {
  const d = (Date.now() / 1000 - ts) / 86400
  if (d < 1) return 'Hari ini'
  if (d < 2) return 'Kemarin'
  if (d < 7) return `${Math.floor(d)} hari lalu`
  return new Date(ts * 1000).toLocaleDateString('id-ID', { day: 'numeric', month: 'short', year: 'numeric' })
}

export default function HistoryPage({
  currentId,
  onResume,
  onClearCurrent,
}: {
  currentId: string | null
  onResume: (id: string) => void
  onClearCurrent: () => void
}) {
  const [items, setItems] = useState<SessionItem[] | null>(null)
  const [error, setError] = useState(false)
  const [deleteError, setDeleteError] = useState(false)

  useEffect(() => {
    api.sessions().then(setItems).catch(() => setError(true))
  }, [])

  const remove = async (id: string) => {
    setDeleteError(false)
    try {
      await api.deleteSession(id)
      setItems((l) => l?.filter((s) => s.id !== id) ?? null)
      if (id === currentId) onClearCurrent()
    } catch {
      setDeleteError(true)
    }
  }

  return (
    <div className="mx-auto max-w-[28rem] px-6 pt-8 pb-10 sm:max-w-xl md:max-w-3xl md:px-10 md:py-8">
      <h1 className="font-display text-[1.65rem] leading-tight font-medium tracking-tight md:text-4xl">Riwayat Chat</h1>
      <p className="mt-2 text-[#5f7364]">Lanjutkan percakapan dari mana kamu berhenti.</p>
      {error && <p className="mt-8 text-[#7a8a7a]">Riwayat tidak bisa dimuat. Pastikan backend sedang berjalan.</p>}
      {deleteError && <p className="mt-4 text-sm text-[#7a3b28]">Gagal menghapus percakapan. Coba lagi sebentar.</p>}
      {items === null && !error && (
        <div className="mt-8 flex items-center gap-2 text-[#7a8a7a]">
          <Loader2 size={18} className="animate-spin" /> Memuat riwayat percakapan...
        </div>
      )}
      {items && items.length === 0 && <p className="mt-8 text-[#7a8a7a]">Belum ada percakapan. Mulai dengan menyebutkan bahan di dapurmu.</p>}
      <ul className="mt-8 space-y-4 md:mt-6 md:space-y-3">
        {items?.map((it) => (
          <li
            key={it.id}
            className={`flex items-center gap-3 rounded-2xl border bg-white p-4 shadow-[0_2px_12px_rgba(47,74,56,0.06)] md:gap-4 ${
              it.id === currentId ? 'border-[#6f8a6f]' : 'border-[#e8e2d2]'
            }`}
          >
            <div className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-[#eef2e2] text-[#2f4a38]">
              <MessageSquare size={18} />
            </div>
            <div className="min-w-0 flex-1">
              <p className="truncate font-medium">
                {it.title}
                {it.id === currentId && <span className="ml-2 rounded-full bg-[#eef2e2] px-2 py-0.5 text-[11px] text-[#355240]">Aktif</span>}
              </p>
              <p className="text-xs text-[#8a9a8a]">
                {rel(it.updated)} · {it.n} pesan
              </p>
            </div>
            <button
              type="button"
              onClick={() => onResume(it.id)}
              aria-label="Lanjutkan percakapan"
              className="flex shrink-0 items-center gap-1.5 rounded-lg px-3 py-2 text-sm font-medium text-[#355240] hover:bg-[#eef2e2]"
            >
              <RotateCcw size={14} /> <span className="hidden sm:inline">Lanjutkan</span>
            </button>
            <button
              type="button"
              onClick={() => remove(it.id)}
              aria-label="Hapus percakapan"
              className="flex shrink-0 items-center rounded-lg p-2 text-[#a0705a] hover:bg-[#fbeee9]"
            >
              <Trash2 size={15} />
            </button>
          </li>
        ))}
      </ul>
    </div>
  )
}
