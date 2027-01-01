import type { ReactNode } from 'react'
import { Card } from '@/components/ui/card'

export const KpiCard = ({ label, value, note }: { label: ReactNode; value: ReactNode; note?: ReactNode }) => (
  <Card className="p-4 sm:p-4">
    <div className="text-muted text-sm">{label}</div>
    <div className="mt-1 text-2xl font-semibold tracking-tight break-words">{value}</div>
    {note && <div className="text-muted mt-0.5 text-sm">{note}</div>}
  </Card>
)
