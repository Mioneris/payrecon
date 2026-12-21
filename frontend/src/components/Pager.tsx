type Props = {
  limit: number
  offset: number
  total: number
  disabled?: boolean
  onChange: (offset: number) => void
}

// Offset pagination of the backend lists ({items, total, limit, offset}): back / forward with the range shown.
export function Pager({ limit, offset, total, disabled = false, onChange }: Props) {
  if (total <= limit && offset === 0) return null
  const first = total === 0 ? 0 : offset + 1
  const last = Math.min(offset + limit, total)
  return (
    <nav className="pager" aria-label="Страницы">
      <button
        type="button"
        className="button button--ghost"
        disabled={disabled || offset === 0}
        onClick={() => onChange(Math.max(offset - limit, 0))}
      >
        ← Назад
      </button>
      <span className="pager__range">
        {first}–{last} из {total}
      </span>
      <button
        type="button"
        className="button button--ghost"
        disabled={disabled || offset + limit >= total}
        onClick={() => onChange(offset + limit)}
      >
        Вперёд →
      </button>
    </nav>
  )
}
