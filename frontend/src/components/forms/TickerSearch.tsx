import { useQuery } from '@tanstack/react-query'
import { Search } from 'lucide-react'
import { useEffect, useId, useRef, useState } from 'react'
import { api } from '@/api/client'
import type { SearchResult } from '@/api/types'
import { Input } from '@/components/ui/form'
import { cn } from '@/lib/utils'

interface Props {
  label: string
  placeholder?: string
  onSelect: (r: SearchResult) => void
  /** Empty the box after a choice (navigation) instead of showing the chosen ticker (forms). */
  clearOnSelect?: boolean
  inputId?: string
  invalid?: boolean
}

/** Type-ahead following the ARIA combobox pattern: arrows move, Enter picks, Escape closes. */
export default function TickerSearch({ label, placeholder, onSelect, clearOnSelect, inputId, invalid }: Props) {
  const [text, setText] = useState('')
  const [query, setQuery] = useState('')
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(0)
  const listId = useId()
  const box = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const t = setTimeout(() => setQuery(text.trim()), 200)
    return () => clearTimeout(t)
  }, [text])

  const search = useQuery({
    queryKey: ['search', query],
    queryFn: () => api.search(query),
    enabled: open && query.length > 0,
    staleTime: 300_000,
  })
  const results = search.data ?? []
  const visible = open && text.trim().length > 0
  const settled = query === text.trim() && !search.isFetching

  const pick = (r: SearchResult) => {
    onSelect(r)
    setText(clearOnSelect ? '' : r.symbol)
    setOpen(false)
  }

  return (
    <div
      ref={box}
      className="relative"
      onBlur={(e) => {
        if (!box.current?.contains(e.relatedTarget)) setOpen(false)
      }}
    >
      <Search className="text-muted pointer-events-none absolute top-2.5 left-3 size-4" aria-hidden />
      <Input
        id={inputId}
        role="combobox"
        aria-label={label}
        aria-expanded={visible}
        aria-controls={listId}
        aria-autocomplete="list"
        aria-activedescendant={visible && results[active] ? `${listId}-${active}` : undefined}
        aria-invalid={invalid}
        autoComplete="off"
        spellCheck={false}
        maxLength={40}
        className="pl-9"
        placeholder={placeholder}
        value={text}
        onFocus={() => setOpen(true)}
        onChange={(e) => {
          setText(e.target.value)
          setActive(0)
          setOpen(true)
        }}
        onKeyDown={(e) => {
          if (e.key === 'Escape' && visible) {
            e.stopPropagation()
            setOpen(false)
          } else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
            e.preventDefault()
            setOpen(true)
            if (results.length) setActive((i) => (i + (e.key === 'ArrowDown' ? 1 : -1) + results.length) % results.length)
          } else if (e.key === 'Enter' && visible) {
            e.preventDefault()
            if (settled && results[active]) pick(results[active])
          }
        }}
      />
      {visible && (
        <div className="border-line bg-surface absolute inset-x-0 top-full z-50 mt-1 max-h-80 min-w-64 overflow-y-auto rounded-xl border p-1 shadow-xl">
          <ul id={listId} role="listbox" aria-label="Matching stocks">
            {results.map((r, i) => (
              <li
                key={r.symbol}
                id={`${listId}-${i}`}
                role="option"
                aria-selected={i === active}
                className={cn('flex cursor-pointer items-baseline gap-2 rounded-lg px-2.5 py-2 text-sm', i === active && 'bg-sunken')}
                onMouseEnter={() => setActive(i)}
                onMouseDown={(e) => e.preventDefault()}
                onClick={() => pick(r)}
              >
                <span className="font-semibold">{r.symbol}</span>
                <span className="text-muted min-w-0 flex-1 truncate">{r.name}</span>
                <span className="text-muted text-xs">{r.exchange}</span>
              </li>
            ))}
          </ul>
          {results.length === 0 && (
            <p role="status" className="text-muted px-2.5 py-2 text-sm">
              {search.isError ? 'Search is unavailable right now.' : settled ? 'No matching US or Indian stock.' : 'Searching…'}
            </p>
          )}
        </div>
      )}
    </div>
  )
}
