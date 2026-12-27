import { useQuery } from '@tanstack/react-query'
import { getListing, searchListings } from '../api/listings'
import { untilAwake } from '../api/wake'
import type { SearchParams } from '../types'

export const useListings = (params: SearchParams) =>
  useQuery({
    queryKey: ['listings', params],
    // untilAwake already retries within its own limit, so React Query must not multiply it.
    queryFn: ({ signal }) => untilAwake((options) => searchListings(params, options), signal),
    retry: false,
    placeholderData: (prev) => prev,
  })

export const useListing = (id: number) =>
  useQuery({
    queryKey: ['listing', id],
    queryFn: ({ signal }) => untilAwake((options) => getListing(id, options), signal),
    retry: false,
    enabled: !!id,
  })
