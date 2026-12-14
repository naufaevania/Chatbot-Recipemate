import { useState, type ReactNode } from 'react'
import { imgSrc, type RecipeCardData } from '../api'

// Gambar resep. Bila resep belum punya gambar atau gambar gagal dimuat, tampil gradien warna per negara + emoji.
const gradient = (hue: number) => ({ background: `linear-gradient(135deg, hsl(${hue} 45% 84%), hsl(${(hue + 40) % 360} 42% 72%))` })

export default function RecipeImage({
  recipe,
  className = '',
  emojiClassName = 'text-6xl',
  children,
}: {
  recipe: Pick<RecipeCardData, 'name' | 'hue' | 'emoji' | 'image_url'>
  className?: string
  emojiClassName?: string
  children?: ReactNode
}) {
  const [failed, setFailed] = useState(false)
  const src = recipe.image_url && !failed ? imgSrc(recipe.image_url) : null
  return (
    <div style={gradient(recipe.hue)} className={`relative flex items-center justify-center overflow-hidden ${className}`}>
      {src ? (
        <img
          src={src}
          alt={recipe.name}
          loading="lazy"
          decoding="async"
          onError={() => setFailed(true)}
          className="absolute inset-0 size-full object-cover transition duration-500 group-hover:scale-105"
        />
      ) : (
        <span className={emojiClassName} aria-hidden>
          {recipe.emoji}
        </span>
      )}
      {children}
    </div>
  )
}
