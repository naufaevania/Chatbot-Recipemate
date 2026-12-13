import { ChefHat, Compass, Heart, History, Home, Plus, Sparkles } from 'lucide-react'

export type Page = 'home' | 'explore' | 'favorites' | 'history' | 'detail'

const items = [
  { id: 'home', label: 'Beranda', icon: Home },
  { id: 'explore', label: 'Jelajah Resep', icon: Compass },
  { id: 'favorites', label: 'Favorit', icon: Heart },
  { id: 'history', label: 'Riwayat Chat', icon: History },
] as const

export default function Sidebar({ page, go, onNewChat }: { page: Page; go: (p: Page) => void; onNewChat: () => void }) {
  return (
    <>
    <header className="flex shrink-0 items-center gap-2.5 border-b border-[#e8e2d2] bg-[#f3eedd] px-6 pb-4 pt-[calc(max(env(safe-area-inset-top),1.75rem)+0.75rem)] md:hidden">
      <div className="flex size-8 items-center justify-center rounded-lg bg-[#2f4a38] text-[#f3eedd]"><ChefHat size={18} /></div>
      <span className="font-display text-lg font-semibold tracking-tight">RecipeMate</span>
      <button onClick={onNewChat} aria-label="Percakapan baru" className="ml-auto flex items-center gap-1 rounded-lg bg-[#2f4a38] px-2.5 py-1.5 text-xs font-medium text-white"><Plus size={14} /> Baru</button>
    </header>
    <nav className="order-last mx-6 mt-2 mb-[max(1rem,env(safe-area-inset-bottom))] flex shrink-0 gap-1 rounded-2xl border border-[#e8e2d2] bg-[#f3eedd] p-1.5 shadow-[0_4px_16px_rgba(47,74,56,0.1)] md:hidden">
      {items.map(({ id, label, icon: Icon }) => {
        const active = page === id
        return (
          <button key={id} onClick={() => go(id)} className={`flex min-w-0 flex-1 flex-col items-center gap-1 rounded-xl py-2 text-[10.5px] font-medium transition ${active ? 'bg-[#2f4a38] text-white' : 'text-[#4b6252]'}`}>
            <Icon size={18} /> <span className="max-w-full truncate px-1">{label}</span>
          </button>
        )
      })}
    </nav>
    <aside className="hidden w-64 shrink-0 md:flex md:flex-col border-r border-[#e8e2d2] bg-[#f3eedd] p-5">
      <div className="mb-8 flex items-center gap-2.5 px-2 pt-1">
        <div className="flex size-10 items-center justify-center rounded-xl bg-[#2f4a38] text-[#f3eedd]"><ChefHat size={22} /></div>
        <span className="font-display text-2xl font-semibold tracking-tight">RecipeMate</span>
      </div>
      <button onClick={onNewChat} className="mb-3 flex items-center justify-center gap-2 rounded-xl border border-[#cfd9bd] bg-white px-3.5 py-2.5 text-sm font-medium text-[#2f4a38] transition hover:bg-[#eef2e2]"><Plus size={16} /> Percakapan baru</button>
      <nav className="flex flex-col gap-1">
        {items.map(({ id, label, icon: Icon }) => {
          const active = page === id
          return (
            <button key={id} onClick={() => go(id)}
              className={`flex items-center gap-3 rounded-xl px-3.5 py-3 text-sm font-medium transition ${active ? 'bg-[#2f4a38] text-white shadow-md' : 'text-[#4b6252] hover:bg-[#e6e8d3]'}`}>
              <Icon size={18} /> {label}
            </button>
          )
        })}
      </nav>
      <div className="mt-auto rounded-2xl bg-[#dfe7cf] p-4">
        <Sparkles size={18} className="text-[#2f4a38]" />
        <p className="mt-2 text-sm font-semibold">Masak dari bahan yang ada</p>
        <p className="mt-1 text-xs leading-relaxed text-[#5a7060]">Sebutkan bahan di dapurmu dan dapatkan ide resep dalam hitungan detik.</p>
      </div>
    </aside>
    </>
  )
}
