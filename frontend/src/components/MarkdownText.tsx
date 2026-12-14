import type { ReactNode } from 'react'

// Sorot takaran/ukuran dapur umum di dalam teks agar mudah dipindai saat memasak.
const MEASURE_RE =
  /(\b\d+(?:[.,/–-]\d+)?\s*(?:gram|gr|kg|ml|liter|sdm|sdt|cup|gelas|butir|siung|lembar|batang|ekor|potong|ikat|bungkus|buah|cm|menit|jam|°[CF]|g)\b|[½¼¾⅓⅔]\s*(?:sdm|sdt|cup|buah|butir|liter|kg|g)?)/gi

function highlightMeasurements(text: string, keyPrefix: string): ReactNode[] {
  const parts = text.split(MEASURE_RE)
  return parts.map((part, idx) => {
    if (!part) return null
    if (idx % 2 === 1) {
      return (
        <span
          key={`${keyPrefix}-m-${idx}`}
          className="rounded bg-[#e6edd6] px-1 py-0.5 font-medium text-[#223d2c]"
        >
          {part}
        </span>
      )
    }
    return part
  })
}

function renderInline(line: string, keyPrefix: string): ReactNode[] {
  // Tangani **tebal**, *miring*, dan `kode` secara aman tanpa dangerouslySetInnerHTML
  const tokens = line.split(/(\*\*[^*]+\*\*|\*[^*]+\*|`[^`]+`)/g)
  return tokens.map((tok, i) => {
    if (!tok) return null
    if (tok.startsWith('**') && tok.endsWith('**') && tok.length > 4) {
      return (
        <strong key={`${keyPrefix}-b-${i}`} className="font-semibold text-[#1a3123]">
          {highlightMeasurements(tok.slice(2, -2), `${keyPrefix}-bi-${i}`)}
        </strong>
      )
    }
    if (tok.startsWith('*') && tok.endsWith('*') && tok.length > 2) {
      return (
        <em key={`${keyPrefix}-em-${i}`} className="italic">
          {highlightMeasurements(tok.slice(1, -1), `${keyPrefix}-ei-${i}`)}
        </em>
      )
    }
    if (tok.startsWith('`') && tok.endsWith('`') && tok.length > 2) {
      return (
        <code key={`${keyPrefix}-c-${i}`} className="rounded bg-[#e8e3d1] px-1.5 py-0.5 text-[0.9em]">
          {tok.slice(1, -1)}
        </code>
      )
    }
    return <span key={`${keyPrefix}-t-${i}`}>{highlightMeasurements(tok, `${keyPrefix}-ti-${i}`)}</span>
  })
}

export default function MarkdownText({ text }: { text: string }) {
  const lines = text.replace(/\r\n/g, '\n').split('\n')
  const blocks: ReactNode[] = []
  let i = 0

  while (i < lines.length) {
    const raw = lines[i]
    const trimmed = raw.trim()

    if (!trimmed) {
      i++
      continue
    }

    // Heading (#, ##, ###)
    const hMatch = trimmed.match(/^#{1,3}\s+(.+)$/)
    if (hMatch) {
      blocks.push(
        <p key={`h-${i}`} className="font-semibold text-[#1b3425] mt-1.5 first:mt-0">
          {renderInline(hMatch[1], `h-${i}`)}
        </p>,
      )
      i++
      continue
    }

    // Bullet list (- atau *)
    if (/^[-*•]\s+/.test(trimmed)) {
      const items: string[] = []
      const start = i
      while (i < lines.length && /^\s*[-*•]\s+/.test(lines[i])) {
        items.push(lines[i].trim().replace(/^[-*•]\s+/, ''))
        i++
      }
      blocks.push(
        <ul key={`ul-${start}`} className="space-y-1.5 pl-1">
          {items.map((item, j) => (
            <li key={`li-${start}-${j}`} className="flex items-start gap-2.5">
              <span className="mt-2 size-1.5 shrink-0 rounded-full bg-[#4a6b54]" />
              <span className="min-w-0 flex-1">{renderInline(item, `ul-${start}-${j}`)}</span>
            </li>
          ))}
        </ul>,
      )
      continue
    }

    // Numbered list (1. ...)
    if (/^\d{1,2}\.\s+/.test(trimmed)) {
      const items: { num: string; body: string }[] = []
      const start = i
      while (i < lines.length && /^\s*\d{1,2}\.\s+/.test(lines[i])) {
        const m = lines[i].trim().match(/^(\d{1,2})\.\s+(.+)$/)
        if (m) items.push({ num: m[1], body: m[2] })
        i++
      }
      blocks.push(
        <ol key={`ol-${start}`} className="space-y-2">
          {items.map((item, j) => (
            <li key={`oli-${start}-${j}`} className="flex items-start gap-2.5">
              <span className="mt-0.5 flex size-5 shrink-0 items-center justify-center rounded-full bg-[#2f4a38] text-[11px] font-semibold text-white">
                {item.num}
              </span>
              <span className="min-w-0 flex-1">{renderInline(item.body, `ol-${start}-${j}`)}</span>
            </li>
          ))}
        </ol>,
      )
      continue
    }

    // Normal paragraph
    const paraLines: string[] = []
    const start = i
    while (
      i < lines.length &&
      lines[i].trim() !== '' &&
      !/^#{1,3}\s+/.test(lines[i].trim()) &&
      !/^\s*[-*•]\s+/.test(lines[i]) &&
      !/^\s*\d{1,2}\.\s+/.test(lines[i])
    ) {
      paraLines.push(lines[i].trim())
      i++
    }
    blocks.push(
      <p key={`p-${start}`} className="leading-relaxed">
        {paraLines.map((pl, j) => (
          <span key={`pl-${start}-${j}`}>
            {j > 0 && <br />}
            {renderInline(pl, `p-${start}-${j}`)}
          </span>
        ))}
      </p>,
    )
  }

  return <div className="space-y-2.5">{blocks}</div>
}
