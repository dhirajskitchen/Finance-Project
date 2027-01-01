import type { ComponentProps, ReactNode } from 'react'
import { cn } from '@/lib/utils'

export const Card = ({ className, ...props }: ComponentProps<'section'>) => (
  <section className={cn('border-line bg-surface min-w-0 rounded-xl border p-4 sm:p-5', className)} {...props} />
)

interface HeaderProps {
  title: ReactNode
  hint?: ReactNode
  children?: ReactNode
}

export const CardHeader = ({ title, hint, children }: HeaderProps) => (
  <header className="mb-4 flex flex-wrap items-start justify-between gap-x-4 gap-y-2">
    <div className="min-w-0">
      <h2 className="text-base font-semibold">{title}</h2>
      {hint && <p className="text-muted mt-0.5 text-sm">{hint}</p>}
    </div>
    {children}
  </header>
)
