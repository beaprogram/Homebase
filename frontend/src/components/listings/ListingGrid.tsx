import { useEffect, useState } from 'react'
import type { Listing } from '../../types'
import ListingCard from './ListingCard'
import Button from '../ui/Button'
import Spinner from '../ui/Spinner'

const SLOW_AFTER_MS = 5_000
const LONG_WAIT_MS = 60_000
const PROJECT_URL = 'https://github.com/beaprogram/Homebase#readme'

interface ListingGridProps {
  listings: Listing[]
  isLoading: boolean
  isError?: boolean
  onRetry?: () => void
  totalElements?: number
}

const clock = (seconds: number) => `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`

function Loading() {
  const [seconds, setSeconds] = useState(0)
  useEffect(() => {
    const timer = setInterval(() => setSeconds((s) => s + 1), 1_000)
    return () => clearInterval(timer)
  }, [])

  return (
    <div className="flex flex-col items-center gap-4 py-20 text-center">
      <Spinner size="lg" />
      <div role="status" className="max-w-sm text-sm text-slate-500">
        <span className="sr-only">Loading listings</span>
        {seconds * 1_000 >= SLOW_AFTER_MS && (
          <p>The demo server sleeps when nobody is using it. It is starting now, which can take up to four minutes.</p>
        )}
        {seconds * 1_000 >= LONG_WAIT_MS && (
          <p className="mt-2">
            Still starting. Your search will appear here on its own. Meanwhile, you can{' '}
            <a className="text-primary-600 underline" href={PROJECT_URL}>read about the project</a>.
          </p>
        )}
      </div>
      {/* Outside the status region, so a screen reader does not read out every second. */}
      {seconds * 1_000 >= SLOW_AFTER_MS && (
        <p aria-hidden="true" className="text-xs tabular-nums text-slate-400">Waiting {clock(seconds)}</p>
      )}
    </div>
  )
}

export default function ListingGrid({ listings, isLoading, isError, onRetry, totalElements }: ListingGridProps) {
  if (isLoading) return <Loading />

  // Kept apart from the empty result below: "no listings found" would blame the visitor's filters.
  if (isError) {
    return (
      <div role="alert" className="text-center py-20 text-slate-500">
        <p className="font-medium">Listings could not be loaded</p>
        <p className="text-sm mt-1">The demo server did not answer in time. Your filters are unchanged.</p>
        <p className="text-sm mt-1">
          It is often ready a moment later, so try again, or{' '}
          <a className="text-primary-600 underline" href={PROJECT_URL}>see the project page</a>.
        </p>
        {onRetry && (
          <Button variant="secondary" className="mt-4" onClick={onRetry}>Try again</Button>
        )}
      </div>
    )
  }

  if (listings.length === 0) {
    return (
      <div className="text-center py-20 text-slate-500">
        <svg className="w-12 h-12 mx-auto mb-3 text-slate-300" fill="none" stroke="currentColor" viewBox="0 0 24 24">
          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5}
            d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z" />
        </svg>
        <p className="font-medium">No listings found</p>
        <p className="text-sm mt-1">Try adjusting your filters</p>
      </div>
    )
  }

  return (
    <div>
      {totalElements != null && (
        <p className="text-sm text-slate-500 mb-4">{totalElements.toLocaleString()} listings found</p>
      )}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-6">
        {listings.map((l) => (
          <ListingCard key={l.id} listing={l} />
        ))}
      </div>
    </div>
  )
}
