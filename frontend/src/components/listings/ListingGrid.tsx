import { useEffect, useState } from 'react'
import type { Listing } from '../../types'
import ListingCard from './ListingCard'
import Button from '../ui/Button'
import Spinner from '../ui/Spinner'

const SLOW_AFTER_MS = 5_000

interface ListingGridProps {
  listings: Listing[]
  isLoading: boolean
  isError?: boolean
  onRetry?: () => void
  totalElements?: number
}

function Loading() {
  const [slow, setSlow] = useState(false)
  useEffect(() => {
    const timer = setTimeout(() => setSlow(true), SLOW_AFTER_MS)
    return () => clearTimeout(timer)
  }, [])

  return (
    <div role="status" className="flex flex-col items-center gap-4 py-20 text-center">
      <Spinner size="lg" />
      <span className="sr-only">Loading listings</span>
      {slow && (
        <p className="max-w-sm text-sm text-slate-500">
          The demo server sleeps when nobody is using it. Starting it can take up to four minutes.
        </p>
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
        <p className="text-sm mt-1">The server did not answer. Your filters are unchanged.</p>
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
