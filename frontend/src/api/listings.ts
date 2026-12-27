import client from './client'
import type { AttemptOptions } from './wake'
import type { Listing, Page, SearchParams } from '../types'

export const searchListings = (params: SearchParams, options?: AttemptOptions) =>
  client.get<Page<Listing>>('/api/listings', { params, ...options }).then((r) => r.data)

export const getListing = (id: number, options?: AttemptOptions) =>
  client.get<Listing>(`/api/listings/${id}`, options).then((r) => r.data)
