/**
 * Salin teks ke clipboard secara asynchronous.
 * Memakai navigator.clipboard.writeText terlebih dahulu, dengan fallback textarea + execCommand('copy')
 * untuk origin HTTP non-localhost atau lingkungan yang membatasi Clipboard API.
 */
export async function copyText(text: string): Promise<boolean> {
  if (!text) return false

  if (typeof navigator !== 'undefined' && navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
    try {
      await navigator.clipboard.writeText(text)
      return true
    } catch {
      // Lanjut ke fallback textarea di bawah bila writeText ditolak
    }
  }

  if (typeof document === 'undefined' || !document.body) return false

  const activeEl =
    typeof HTMLElement !== 'undefined' && document.activeElement instanceof HTMLElement
      ? document.activeElement
      : null
  const textarea = document.createElement('textarea')
  textarea.value = text
  textarea.setAttribute('readonly', '')
  textarea.style.position = 'fixed'
  textarea.style.top = '-9999px'
  textarea.style.left = '-9999px'
  textarea.style.opacity = '0'
  document.body.appendChild(textarea)

  try {
    textarea.focus({ preventScroll: true })
    textarea.select()
    textarea.setSelectionRange(0, text.length)
    return document.execCommand('copy')
  } catch {
    return false
  } finally {
    document.body.removeChild(textarea)
    activeEl?.focus({ preventScroll: true })
  }
}
