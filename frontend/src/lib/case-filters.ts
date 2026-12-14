export const PAGE_SIZE = 25
export const SEVERITIES = ['high', 'medium', 'low'] as const
export const STATUSES = ['open', 'confirmed', 'dismissed', 'needs_info'] as const
export const SORTS = ['-risk', 'risk', '-exposure', 'exposure'] as const

export type CaseFilters = {
  severity?: (typeof SEVERITIES)[number]
  status?: (typeof STATUSES)[number]
  detector?: string
  department?: string
  entity?: string
  min_exposure?: number
  max_exposure?: number
  sort: (typeof SORTS)[number]
  page: number
}

const oneOf = <T extends string>(allowed: readonly T[], value: string | null) => allowed.find((a) => a === value)
const text = (value: string | null, max: number) => value?.trim().slice(0, max) || undefined
const amount = (value: string | null) => {
  const n = Number(value)
  return value?.trim() && Number.isFinite(n) && n >= 0 ? n : undefined
}

/** Reads the filters from the URL. Anything the API would refuse (a hand-edited link) is ignored. */
export function readFilters(params: URLSearchParams): CaseFilters {
  const page = Number(params.get('page'))
  return {
    severity: oneOf(SEVERITIES, params.get('severity')),
    status: oneOf(STATUSES, params.get('status')),
    detector: text(params.get('detector'), 100),
    department: text(params.get('department'), 100),
    entity: text(params.get('entity'), 200),
    min_exposure: amount(params.get('min_exposure')),
    max_exposure: amount(params.get('max_exposure')),
    sort: oneOf(SORTS, params.get('sort')) ?? '-risk',
    page: Number.isSafeInteger(page) && page > 0 ? page : 1,
  }
}

/** The URL after changing some filters. Empty values leave the URL; any change but paging goes back to page 1. */
export function changeFilters(params: URLSearchParams, changes: Partial<Record<keyof CaseFilters, string | number>>): URLSearchParams {
  const next = new URLSearchParams(params)
  if (!('page' in changes)) next.delete('page')
  for (const [key, value] of Object.entries(changes)) {
    const isDefault = value === '' || (key === 'sort' && value === '-risk') || (key === 'page' && value === 1)
    if (isDefault) next.delete(key)
    else next.set(key, String(value))
  }
  return next
}

export function toQuery({ page, ...filters }: CaseFilters) {
  return { ...filters, limit: PAGE_SIZE, offset: (page - 1) * PAGE_SIZE }
}
