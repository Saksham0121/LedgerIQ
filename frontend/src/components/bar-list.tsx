import { Link } from 'react-router'

export type Bar = { name: string; label: string; value: number; display: string; note?: string; to?: string }

/** Horizontal bars as a list: labels wrap instead of being cut, every value is printed, and bars can be links. */
export function BarList({ bars }: { bars: Bar[] }) {
  const max = Math.max(...bars.map((b) => b.value), 0)
  return (
    <ul className="grid gap-1">
      {bars.map((bar) => {
        const body = (
          <>
            <span className="flex items-baseline justify-between gap-4">
              <span className="min-w-0 break-words">{bar.label}</span>
              <span className="shrink-0 tabular-nums">
                {bar.note && <span className="mr-2 text-xs text-muted-foreground">{bar.note}</span>}
                {bar.display}
              </span>
            </span>
            <span
              aria-hidden
              className="mt-1 block h-2 min-w-px rounded-r bg-chart-1"
              style={{ width: max > 0 ? `${(Math.max(bar.value, 0) / max) * 100}%` : 0 }}
            />
          </>
        )
        return (
          <li key={bar.name}>
            {bar.to ? (
              <Link to={bar.to} className="-mx-2 block rounded-md px-2 py-1.5 outline-none hover:bg-muted focus-visible:ring-3 focus-visible:ring-ring/50">
                {body}
              </Link>
            ) : (
              <div className="py-1.5">{body}</div>
            )}
          </li>
        )
      })}
    </ul>
  )
}
