import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { api, setOwnerToken, type ContextRecipeInfo, type HealthInfo, type Msg } from './api'
import Sidebar, { type Page } from './components/Sidebar'
import ChatPage from './components/ChatPage'
import ExplorePage from './components/ExplorePage'
import FavoritesPage from './components/FavoritesPage'
import DetailPage from './components/DetailPage'
import HistoryPage from './components/HistoryPage'

const intro: Msg = {
  role: 'ai',
  text: 'Halo, aku RecipeMate! Ceritakan bahan yang ada di dapurmu, masakan yang lagi kamu idamkan, atau tanyakan tips memasak, nanti kubantu.',
}
const SESSION_KEY = 'recipemate_session'
const EXPLORE_SCROLL_KEY = 'recipemate_explore_scroll'
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms))
const MIN_THINK_MS = 750

export default function App() {
  const [page, setPage] = useState<Page>('home')
  const [from, setFrom] = useState<Page>('home')
  const [recipeId, setRecipeId] = useState<number | null>(null)
  const [messages, setMessages] = useState<Msg[]>([intro])
  const [thinking, setThinking] = useState(false)
  const [sessionId, setSessionId] = useState<string | null>(() => localStorage.getItem(SESSION_KEY))
  const [focus, setFocus] = useState<ContextRecipeInfo | null>(null)
  const [health, setHealth] = useState<HealthInfo | null>(null)
  const focusBubblePending = useRef(false)
  const clearFocusPending = useRef(false)
  const mainRef = useRef<HTMLElement>(null)
  const prevPage = useRef<Page>('home')
  const exploreScrollRef = useRef<number>(Number(sessionStorage.getItem(EXPLORE_SCROLL_KEY) || 0) || 0)
  const favoritesScrollRef = useRef<number>(0)

  const saveCurrentScroll = (curPage: Page) => {
    const top = mainRef.current?.scrollTop ?? 0
    if (curPage === 'explore') {
      exploreScrollRef.current = top
      sessionStorage.setItem(EXPLORE_SCROLL_KEY, String(top))
    } else if (curPage === 'favorites') {
      favoritesScrollRef.current = top
    }
  }

  const navigatePage = (next: Page) => {
    saveCurrentScroll(page)
    setPage(next)
  }

  const resetExploreScroll = () => {
    exploreScrollRef.current = 0
    sessionStorage.setItem(EXPLORE_SCROLL_KEY, '0')
    if (mainRef.current && page === 'explore') {
      mainRef.current.scrollTop = 0
    }
  }

  useLayoutEffect(() => {
    const el = mainRef.current
    if (el) {
      if (page === 'detail') {
        el.scrollTop = 0
      } else if (page === 'explore') {
        el.scrollTop = exploreScrollRef.current
      } else if (page === 'favorites') {
        el.scrollTop = prevPage.current === 'detail' ? favoritesScrollRef.current : 0
      }
    }
    prevPage.current = page
  }, [page, recipeId])

  const refreshHealth = () => {
    api.health().then(setHealth).catch(() => {})
  }

  const resume = async (id: string) => {
    try {
      const s = await api.session(id)
      const restored: Msg[] = s.messages.map((m) => ({
        role: m.role,
        text: m.text,
        contextRecipe: m.context_recipe ?? undefined,
        picks: m.picks?.length ? m.picks : undefined,
        quick: m.quick_replies?.length ? m.quick_replies : undefined,
        usedGemini: m.used_gemini,
        answerBy: m.answer_by,
        fallbackReason: m.fallback_reason,
        generatedRecipes: m.generated_recipes?.length ? m.generated_recipes : undefined,
      }))
      setMessages(restored)
      setSessionId(id)
      localStorage.setItem(SESSION_KEY, id)
      focusBubblePending.current = false
      clearFocusPending.current = false
      const explicit = s.explicit_focus_recipe
      setFocus(
        explicit
          ? {
              id: explicit.id,
              name: explicit.name,
              emoji: explicit.emoji,
              hue: explicit.hue,
              image_url: explicit.image_url,
            }
          : null,
      )
      setPage('home')
    } catch {
      localStorage.removeItem(SESSION_KEY)
      setSessionId(null)
    }
  }

  useEffect(() => {
    refreshHealth()
    if (sessionId) void resume(sessionId)
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  const clearSessionState = () => {
    setSessionId(null)
    localStorage.removeItem(SESSION_KEY)
    setMessages([intro])
    setFocus(null)
    focusBubblePending.current = false
    clearFocusPending.current = false
  }

  const newChat = () => {
    clearSessionState()
    setPage('home')
  }

  const dismissFocus = () => {
    setFocus(null)
    focusBubblePending.current = false
    clearFocusPending.current = true
  }

  const send = async (text: string) => {
    setPage('home')
    const attachedContext = focus && focusBubblePending.current ? focus : undefined
    focusBubblePending.current = false
    setMessages((m) => [...m, { role: 'user', text, ...(attachedContext ? { contextRecipe: attachedContext } : {}) }])
    setThinking(true)
    const focusId = focus?.id ?? null
    const shouldClearFocus = !focusId && clearFocusPending.current
    clearFocusPending.current = false
    try {
      const [r] = await Promise.all([api.chat(text, sessionId, focusId, shouldClearFocus), sleep(MIN_THINK_MS)])
      setSessionId(r.session_id)
      setOwnerToken(r.owner_token)
      localStorage.setItem(SESSION_KEY, r.session_id)
      setMessages((m) => [
        ...m,
        {
          role: 'ai',
          text: r.reply,
          picks: r.picks.length ? r.picks : undefined,
          quick: r.quick_replies,
          animate: true,
          usedGemini: r.used_gemini,
          answerBy: r.answer_by,
          fallbackReason: r.fallback_reason,
          generatedRecipes: r.generated_recipes?.length ? r.generated_recipes : undefined,
        },
      ])
      refreshHealth()
    } catch (err) {
      const detail = err instanceof Error ? err.message : 'Gagal terhubung'
      const rateLimited = /kuota|batas laju|batas penggunaan/i.test(detail)
      setMessages((m) => [
        ...m,
        {
          role: 'ai',
          error: true,
          retryText: text,
          text: rateLimited
            ? `Layanan AI sedang mencapai batas penggunaan: ${detail} Tunggu hingga kuota tersedia, lalu coba lagi.`
            : `Maaf, permintaan gagal diproses (${detail}). Pastikan server backend berjalan lalu coba kirim ulang pesanmu.`,
        },
      ])
    } finally {
      setThinking(false)
    }
  }

  const regenerate = async () => {
    if (!sessionId || thinking) return
    setThinking(true)
    try {
      const [r] = await Promise.all([api.regenerate(sessionId), sleep(MIN_THINK_MS)])
      setMessages((m) => {
        const trimmed = m.length > 0 && m[m.length - 1].role === 'ai' ? m.slice(0, -1) : m
        return [
          ...trimmed,
          {
            role: 'ai',
            text: r.reply,
            picks: r.picks.length ? r.picks : undefined,
            quick: r.quick_replies,
            animate: true,
            usedGemini: r.used_gemini,
            answerBy: r.answer_by,
            fallbackReason: r.fallback_reason,
            generatedRecipes: r.generated_recipes?.length ? r.generated_recipes : undefined,
          },
        ]
      })
      setOwnerToken(r.owner_token)
      refreshHealth()
    } catch (err) {
      const detail = err instanceof Error ? err.message : 'Gagal membuat ulang'
      setMessages((m) => [
        ...m,
        {
          role: 'ai',
          error: true,
          text: `Maaf, gagal membuat ulang jawaban (${detail}).`,
        },
      ])
    } finally {
      setThinking(false)
    }
  }

  const doneAnimating = (i: number) => setMessages((m) => m.map((x, j) => (j === i ? { ...x, animate: false } : x)))

  const open = (id: number) => {
    saveCurrentScroll(page)
    setFrom(page === 'detail' ? from : page)
    setRecipeId(id)
    setPage('detail')
  }
  const askAbout = (r: ContextRecipeInfo) => {
    clearFocusPending.current = false
    focusBubblePending.current = focus?.id !== r.id || !messages.some((m) => m.contextRecipe?.id === r.id)
    setFocus(r)
    setPage('home')
  }
  const navPage: Page = page === 'detail' ? from : page

  return (
    <div className="flex h-dvh flex-col overflow-hidden md:flex-row">
      <Sidebar page={navPage} go={navigatePage} onNewChat={newChat} />
      <main ref={mainRef} className="min-h-0 min-w-0 flex-1 overflow-x-hidden overflow-y-auto">
        {page === 'home' && (
          <ChatPage
            messages={messages}
            thinking={thinking}
            send={send}
            regenerate={regenerate}
            canRegenerate={!!sessionId && messages.some((m) => m.role === 'user')}
            open={open}
            onAnimated={doneAnimating}
            focus={focus}
            clearFocus={dismissFocus}
            health={health}
          />
        )}
        {page === 'explore' && <ExplorePage open={open} onResetScroll={resetExploreScroll} />}
        {page === 'favorites' && <FavoritesPage open={open} goExplore={() => navigatePage('explore')} />}
        {page === 'history' && <HistoryPage currentId={sessionId} onResume={resume} onClearCurrent={clearSessionState} />}
        {page === 'detail' && recipeId !== null && (
          <DetailPage
            id={recipeId}
            back={() => setPage(from)}
            backLabel={
              from === 'home'
                ? 'Kembali ke rekomendasi'
                : from === 'explore'
                  ? 'Kembali ke daftar resep'
                  : from === 'favorites'
                    ? 'Kembali ke favorit'
                    : 'Kembali'
            }
            askAbout={askAbout}
          />
        )}
      </main>
    </div>
  )
}
