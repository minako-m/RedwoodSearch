import type { SearchFilters } from './api.ts'

function isBlank(value: unknown): boolean {
  return value === undefined || value === null || value === false || value === '' || (Array.isArray(value) && value.length === 0)
}

// True when no filter is set (the search then lists the whole catalog).
export function isEmpty(filters: SearchFilters): boolean {
  return Object.values(filters).every(isBlank)
}

// Filters with blank values dropped and the keyword trimmed, ready to send.
export function cleaned(filters: SearchFilters): SearchFilters {
  const withTrimmedQuery = { ...filters, query: filters.query?.trim() }
  return Object.fromEntries(Object.entries(withTrimmedQuery).filter(([, v]) => !isBlank(v)))
}
