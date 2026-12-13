import { useEffect, useMemo, useRef, useState } from 'react'
import { AlertCircle, BookOpen, Check, ChefHat, Copy, RefreshCw, RotateCcw, SendHorizontal, Sparkles, User, X } from 'lucide-react'
import { imgSrc, type ContextRecipeInfo, type HealthInfo, type Msg } from '../api'
import { copyText } from '../clipboard'
import MarkdownText from './MarkdownText'
import GeneratedRecipeCard from './GeneratedRecipeCard'
import RecipeCard from './RecipeCard'

const thinkingSteps = ['Memahami pertanyaanmu...', 'Mencari konteks & resep...', 'Menyusun jawaban...']

// Teks muncul kata demi kata seperti sedang mengetik. Klik gelembung untuk langsung menampilkan semuanya.
function Typewriter({ text, animate, onTick, onDone }: { text: string; animate: boolean; onTick: () => void; onDone: () => void }) {
  const tokens = useMemo(() => text.split(/(\s+)/), [text])
  const [n, setN] = useState(animate ? 0 : tokens.length)

  useEffect(() => {
    if (!animate) {
      setN(tokens.length)
      return
    }
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
      setN(tokens.length)
      onDone()
      return
    }
    setN(0)
    let i = 0
    const t = setInterval(() => {
      i += 3
      setN(i)
      onTick()
      if (i >= tokens.length) {
        clearInterval(t)
        onDone()
      }
    }, 35)
    return () => clearInterval(t)
  }, [text, animate]) // eslint-disable-line react-hooks/exhaustive-deps

  if (!animate || n >= tokens.length) {
    return <MarkdownText text={text} />
  }

  return (
    <div
      onClick={() => {
        setN(tokens.length)
        onDone()
      }}
      className="cursor-pointer whitespace-pre-line"
      title="Klik untuk tampilkan seluruh jawaban"
    >
      {tokens.slice(0, n).join('')}
    </div>
  )
}

function ContextRecipeBubble({ recipe, onOpen }: { recipe: ContextRecipeInfo; onOpen: (id: number) => void }) {
  const [imgFailed, setImgFailed] = useState(false)
  return (
    <div className="flex justify-end pr-9 md:pr-12">
      <button
        type="button"
        onClick={() => onOpen(recipe.id)}
        title={`Buka detail ${recipe.name}`}
        className="inline-flex max-w-[82%] items-center gap-2.5 rounded-2xl border border-[#cfd9bd] bg-[#eef2e2] px-3 py-2 text-left text-xs font-medium text-[#2f4a38] shadow-[0_2px_8px_rgba(47,74,56,0.06)] transition hover:bg-[#e5edd7] md:max-w-[70%] md:px-3.5 md:text-[13px]"
      >
        {recipe.image_url && !imgFailed ? (
          <img
            src={imgSrc(recipe.image_url)}
            alt={recipe.name}
            onError={() => setImgFailed(true)}
            className="size-8 shrink-0 rounded-lg object-cover"
          />
        ) : (
          <span
            className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-[#dfe7cf] text-base"
            aria-hidden="true"
          >
            {recipe.emoji || '🍽️'}
          </span>
        )}
        <BookOpen size={14} className="shrink-0 text-[#355240]" />
        <span className="truncate">
          Resep <strong className="font-semibold text-[#25402f]">{recipe.name}</strong>
        </span>
      </button>
    </div>
  )
}

function Thinking() {
  const [i, setI] = useState(0)
  useEffect(() => {
    const t = setInterval(() => setI((x) => Math.min(x + 1, thinkingSteps.length - 1)), 850)
    return () => clearInterval(t)
  }, [])
  return (
    <div className="flex gap-3">
      <div className="flex size-8 shrink-0 items-center justify-center rounded-full bg-[#2f4a38] text-white md:size-9">
        <ChefHat size={17} />
      </div>
      <div className="flex items-center gap-2.5 rounded-2xl rounded-tl-sm bg-[#f5f1e2] px-4 py-3.5">
        <span className="flex items-center gap-1.5">
          {[0, 150, 300].map((d) => (
            <span key={d} className="size-2 animate-bounce rounded-full bg-[#8aa58a]" style={{ animationDelay: `${d}ms` }} />
          ))}
        </span>
        <span key={i} className="fade-up text-sm text-[#5f7364]">
          {thinkingSteps[i]}
        </span>
      </div>
    </div>
  )
}

const suggestions = [
  'Aku punya telur, tepung, dan susu',
  'Resep masakan Italia yang vegetarian',
  'Kenapa kue bisa bantat?',
  'Pengganti heavy cream apa ya?',
]

const focusedSuggestions = [
  'Bahan-bahannya apa saja?',
  'Cara masaknya gimana?',
  'Ada bahan yang bisa diganti?',
  'Untuk 2 porsi gimana?',
]

export default function ChatPage({
  messages,
  thinking,
  send,
  regenerate,
  canRegenerate,
  open,
  onAnimated,
  focus,
  clearFocus,
  health,
}: {
  messages: Msg[]
  thinking: boolean
  send: (t: string) => void
  regenerate: () => void
  canRegenerate: boolean
  open: (id: number) => void
  onAnimated: (i: number) => void
  focus: ContextRecipeInfo | null
  clearFocus: () => void
  health: HealthInfo | null
}) {
  const [text, setText] = useState('')
  const [copyState, setCopyState] = useState<{ idx: number; ok: boolean } | null>(null)
  const copyTimer = useRef<number | null>(null)
  const end = useRef<HTMLDivElement>(null)

  useEffect(() => {
    return () => {
      if (copyTimer.current !== null) window.clearTimeout(copyTimer.current)
    }
  }, [])

  useEffect(() => {
    end.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, thinking])

  const geminiReady = !!health?.gemini_enabled && !!health.gemini_verified && !health.gemini_last_error
  const geminiRateLimited = !!health?.gemini_last_error?.includes('(rate_limit)')
  const last = messages[messages.length - 1]
  const defaultChips = focus ? focusedSuggestions : suggestions
  const chips = !thinking && last?.role === 'ai' && last.quick?.length ? last.quick : defaultChips
  const scrollNow = () => end.current?.scrollIntoView({ behavior: 'auto', block: 'end' })
  const submit = (t: string) => {
    if (t.trim() && !thinking) {
      send(t.trim())
      setText('')
    }
  }

  const copyMessage = async (idx: number, content: string) => {
    if (copyTimer.current !== null) window.clearTimeout(copyTimer.current)
    const ok = await copyText(content)
    setCopyState({ idx, ok })
    copyTimer.current = window.setTimeout(() => {
      setCopyState((cur) => (cur?.idx === idx ? null : cur))
    }, 2200)
  }

  return (
    <div className="mx-auto flex min-h-full max-w-[28rem] flex-col px-6 pt-6 pb-5 sm:max-w-xl md:h-full md:max-w-4xl md:px-10 md:py-8">
      <header className="mb-5 flex flex-col gap-2 md:mb-6 md:flex-row md:items-end md:justify-between">
        <div>
          <h1 className="font-display text-[1.65rem] leading-tight font-medium tracking-tight sm:text-3xl md:text-4xl">
            Mau masak apa hari ini?
          </h1>
          <p className="mt-1 line-clamp-2 max-w-2xl text-sm text-[#5f7364] md:mt-2 md:line-clamp-none md:text-base">
            Asisten resep berbasis AI. Sebutkan bahan yang kamu punya, masakan yang diidamkan, atau tanyakan tips memasak.
          </p>
        </div>
        {health && (
          <div
            title={
              geminiReady
                ? `Gemini aktif dan terverifikasi (${health.gemini_model})`
                : health.gemini_enabled
                  ? health.gemini_last_error || 'Client Gemini dikonfigurasi, tetapi belum ada request sukses pada sesi server ini.'
                  : health.gemini_reason || 'Berjalan dalam mode offline (templat + retrieval lokal)'
            }
            className={`inline-flex shrink-0 items-center gap-1.5 self-start rounded-full border px-3 py-1 text-xs font-medium ${
              geminiReady
                ? 'border-[#bfd1b1] bg-[#eef2e2] text-[#2f4a38]'
                : 'border-[#e4d5b7] bg-[#fbf4e4] text-[#7a5d2e]'
            }`}
          >
            <Sparkles size={13} />
            <span>
              {geminiReady
                ? `Gemini Aktif (${health.gemini_model})`
                : health.gemini_enabled
                  ? health.gemini_last_error
                    ? geminiRateLimited
                      ? 'Batas penggunaan Gemini'
                      : 'Gemini Bermasalah'
                    : `Gemini Siap Uji (${health.gemini_model})`
                  : health.online_mode_required
                    ? 'Gemini Perlu API Key'
                    : 'Mode Offline'}
            </span>
          </div>
        )}
      </header>

      <div className="flex min-h-[24rem] flex-1 flex-col overflow-hidden rounded-2xl border border-[#e8e2d2] bg-white shadow-[0_8px_30px_rgba(47,74,56,0.08)] md:min-h-0 md:rounded-3xl">
        <div className="min-h-0 flex-1 space-y-5 overflow-y-auto p-4 sm:p-5 md:space-y-6 md:p-7">
          {messages.map((m, i) => {
            const isLastAi = m.role === 'ai' && i === messages.length - 1 && !m.error && i > 0
            return (
              <div key={i} className="space-y-2">
                {m.role === 'user' && m.contextRecipe && (
                  <ContextRecipeBubble recipe={m.contextRecipe} onOpen={open} />
                )}
                <div className={`flex gap-2 md:gap-3 ${m.role === 'user' ? 'flex-row-reverse' : ''}`}>
                  <div
                    className={`flex size-7 shrink-0 items-center justify-center rounded-full md:size-9 ${
                      m.role === 'user' ? 'bg-[#dfe7cf] text-[#2f4a38]' : 'bg-[#2f4a38] text-white'
                    }`}
                  >
                    {m.role === 'user' ? <User size={17} /> : <ChefHat size={17} />}
                  </div>
                  <div className={`${m.role === 'user' ? 'max-w-[82%] md:max-w-[70%]' : 'min-w-0 flex-1 md:max-w-[90%] md:flex-none md:w-full'}`}>
                    <div
                      className={`rounded-2xl px-3.5 py-2.5 text-sm leading-relaxed md:px-4 md:py-3 md:text-[15px] ${
                        m.role === 'user'
                          ? 'rounded-tr-sm bg-[#2f4a38] text-white whitespace-pre-line'
                          : 'rounded-tl-sm bg-[#f5f1e2] text-[#25402f]'
                      } ${m.error ? 'border border-[#e6b8a8] bg-[#fbeee9] text-[#7a3b28]' : ''}`}
                    >
                      {m.role === 'ai' ? (
                        <Typewriter text={m.text} animate={!!m.animate} onTick={scrollNow} onDone={() => onAnimated(i)} />
                      ) : (
                        m.text
                      )}
                    </div>

                  {m.role === 'ai' && !m.animate && (
                    <div className="mt-1.5 flex flex-wrap items-center gap-2 px-1">
                      {!m.error && i > 0 && (
                        <>
                          <button
                            type="button"
                            onClick={() => copyMessage(i, m.text)}
                            className="inline-flex items-center gap-1 rounded-lg px-2 py-1 text-xs text-[#6a7b6d] transition hover:bg-[#eef2e2] hover:text-[#2f4a38]"
                            aria-label="Salin jawaban"
                          >
                            {copyState?.idx === i ? (
                              copyState.ok ? (
                                <>
                                  <Check size={13} className="text-[#2f4a38]" />
                                  <span className="text-[#2f4a38]">Tersalin!</span>
                                </>
                              ) : (
                                <>
                                  <AlertCircle size={13} className="text-[#a03c2f]" />
                                  <span className="text-[#a03c2f]">Gagal menyalin</span>
                                </>
                              )
                            ) : (
                              <>
                                <Copy size={13} />
                                <span>Salin</span>
                              </>
                            )}
                          </button>
                          {isLastAi && canRegenerate && (
                            <button
                              type="button"
                              onClick={regenerate}
                              disabled={thinking}
                              className="inline-flex items-center gap-1 rounded-lg px-2 py-1 text-xs text-[#6a7b6d] transition hover:bg-[#eef2e2] hover:text-[#2f4a38] disabled:opacity-50"
                              aria-label="Buat ulang jawaban"
                            >
                              <RotateCcw size={13} />
                              <span>Buat ulang</span>
                            </button>
                          )}
                          {m.answerBy && m.answerBy !== 'gemini' && (
                            <span
                              className="ml-auto rounded-full border border-[#e4d5b7] bg-[#fbf4e4] px-2 py-0.5 text-[11px] font-medium text-[#7a5d2e]"
                              title={m.fallbackReason || 'Dijawab menggunakan mesin retrieval & aturan lokal'}
                            >
                              {m.answerBy === 'kuliner_lokal' ? 'Fallback: panduan lokal' : 'Fallback: templat lokal'}
                            </span>
                          )}
                        </>
                      )}
                      {m.error && m.retryText && (
                        <button
                          type="button"
                          onClick={() => submit(m.retryText!)}
                          disabled={thinking}
                          className="inline-flex items-center gap-1.5 rounded-lg border border-[#dfb4a4] bg-white px-2.5 py-1 text-xs font-medium text-[#7a3b28] transition hover:bg-[#fbeee9]"
                        >
                          <RefreshCw size={12} /> Coba kirim ulang
                        </button>
                      )}
                    </div>
                  )}

                  {m.picks && !m.animate && (
                    <div className="fade-up mt-3 grid grid-cols-1 gap-3.5 min-[480px]:grid-cols-2 md:mt-3 md:grid-cols-3 md:gap-3">
                      {m.picks.map((r) => (
                        <RecipeCard key={r.id} recipe={r} onOpen={open} compact />
                      ))}
                    </div>
                  )}

                  {m.generatedRecipes && !m.animate && (
                    <div className="fade-up mt-3 grid grid-cols-1 gap-4 md:grid-cols-2">
                      {m.generatedRecipes.map((recipe, index) => (
                        <GeneratedRecipeCard key={`${recipe.name}-${index}`} recipe={recipe} />
                      ))}
                    </div>
                  )}
                </div>
                </div>
              </div>
            )
          })}
          {thinking && <Thinking />}
          <div ref={end} />
        </div>

        <div className="border-t border-[#eee8d6] bg-[#fdfbf4] p-4">
          {focus && (
            <div className="mb-3 flex items-center gap-2 rounded-xl border border-[#cfd9bd] bg-[#eef2e2] px-3.5 py-2 text-sm text-[#355240]">
              <ChefHat size={15} className="shrink-0 text-[#2f4a38]" />
              <span className="min-w-0 flex-1 truncate">
                Membahas: <strong className="font-semibold text-[#25402f]">{focus.name}</strong>
              </span>
              <button
                type="button"
                onClick={clearFocus}
                aria-label="Hapus fokus resep"
                title="Hapus fokus resep"
                className="rounded-md p-1 text-[#355240] transition hover:bg-[#dfe7cf]"
              >
                <X size={14} />
              </button>
            </div>
          )}
          <div className="-mx-4 mb-3.5 flex gap-2 overflow-x-auto px-4 pb-1 md:mx-0 md:mb-3 md:flex-wrap md:overflow-visible md:px-0 md:pb-0">
            {chips.map((s) => (
              <button
                type="button"
                key={s}
                onClick={() => submit(s)}
                disabled={thinking}
                className="shrink-0 rounded-full border border-[#cfd9bd] bg-[#eef2e2] px-3 py-1.5 text-[13px] font-medium text-[#355240] transition hover:bg-[#dfe7cf] disabled:opacity-50 md:px-3.5 md:text-sm"
              >
                {s}
              </button>
            ))}
          </div>
          <form
            onSubmit={(e) => {
              e.preventDefault()
              submit(text)
            }}
            className="flex items-center gap-2 rounded-2xl border border-[#ddd6c0] bg-white p-1 pl-4 focus-within:border-[#6f8a6f] focus-within:ring-4 focus-within:ring-[#6f8a6f]/15 md:p-1.5 md:pl-5"
          >
            <input
              value={text}
              onChange={(e) => setText(e.target.value)}
              placeholder={focus ? `Tanya lanjutan soal ${focus.name}...` : 'Ketik bahan, nama masakan, negara, atau tips masak...'}
              className="min-w-0 flex-1 bg-transparent py-2 text-base outline-none placeholder:text-[#9aa090] md:py-2.5"
            />
            <button
              type="submit"
              aria-label="Kirim"
              disabled={thinking || !text.trim()}
              className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-[#2f4a38] text-white transition hover:bg-[#233a2c] disabled:opacity-50 md:size-11"
            >
              <SendHorizontal size={18} />
            </button>
          </form>
        </div>
      </div>
    </div>
  )
}
