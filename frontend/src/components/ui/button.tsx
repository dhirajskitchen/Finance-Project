import { cva, type VariantProps } from 'class-variance-authority'
import { Slot } from 'radix-ui'
import type { ComponentProps } from 'react'
import { cn } from '@/lib/utils'

const styles = cva(
  'inline-flex items-center justify-center gap-2 rounded-lg font-medium whitespace-nowrap transition-colors disabled:opacity-50 [&_svg]:size-4 [&_svg]:shrink-0',
  {
    variants: {
      variant: {
        primary: 'bg-accent text-on-accent hover:opacity-90',
        outline: 'border border-line bg-surface hover:bg-sunken',
        ghost: 'hover:bg-sunken',
        danger: 'border border-danger text-danger hover:bg-danger hover:text-surface',
      },
      size: { md: 'h-9 px-3.5 text-sm', sm: 'h-8 px-2.5 text-sm', lg: 'h-11 px-5', icon: 'size-9' },
    },
    defaultVariants: { variant: 'outline', size: 'md' },
  },
)

type Props = ComponentProps<'button'> & VariantProps<typeof styles> & { asChild?: boolean }

export function Button({ className, variant, size, asChild, type = 'button', ...props }: Props) {
  const cls = cn(styles({ variant, size }), className)
  return asChild ? <Slot.Root className={cls} {...props} /> : <button type={type} className={cls} {...props} />
}
