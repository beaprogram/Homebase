import { afterEach, describe, expect, it, vi } from 'vitest'
import { act, fireEvent, render, screen } from '@testing-library/react'
import ListingGrid from '../components/listings/ListingGrid'

describe('ListingGrid', () => {
  afterEach(() => vi.useRealTimers())

  it('explains a slow start instead of only spinning', () => {
    vi.useFakeTimers()
    render(<ListingGrid listings={[]} isLoading />)
    expect(screen.queryByText(/sleeps when nobody is using it/)).not.toBeInTheDocument()

    act(() => vi.advanceTimersByTime(5_000))

    expect(screen.getByText(/sleeps when nobody is using it/)).toBeInTheDocument()
  })

  it('reports a failed request and offers a retry', () => {
    const onRetry = vi.fn()
    render(<ListingGrid listings={[]} isLoading={false} isError onRetry={onRetry} />)

    expect(screen.getByRole('alert')).toHaveTextContent('Listings could not be loaded')
    expect(screen.queryByText('No listings found')).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(onRetry).toHaveBeenCalledOnce()
  })

  it('blames the filters only when the search succeeded with no results', () => {
    render(<ListingGrid listings={[]} isLoading={false} />)
    expect(screen.getByText('No listings found')).toBeInTheDocument()
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })
})
