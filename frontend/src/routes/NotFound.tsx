import { Link } from 'react-router-dom'
import { Button } from '@/components/ui/button'

export default function NotFound() {
  return (
    <main className="grid min-h-dvh place-items-center p-6 text-center">
      <div>
        <h1 className="text-xl font-semibold">Page not found</h1>
        <p className="text-muted mt-1 mb-4">The address may be mistyped, or the page may have moved.</p>
        <Button asChild variant="primary">
          <Link to="/">Go to the dashboard</Link>
        </Button>
      </div>
    </main>
  )
}
