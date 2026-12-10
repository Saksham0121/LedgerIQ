import { useQuery } from '@tanstack/react-query'
import { useSyncExternalStore } from 'react'
import { api, unwrap } from '@/api/client'

const KEY = 'ledgeriq.dataset'
const listeners = new Set<() => void>()

/** The dataset picked in the header, shared by every page and kept across reloads. */
export function useSelectedDataset(): [number | null, (id: number) => void] {
  const raw = useSyncExternalStore(
    (notify) => (listeners.add(notify), () => listeners.delete(notify)),
    () => localStorage.getItem(KEY),
  )
  return [raw ? Number(raw) : null, selectDataset]
}

export function selectDataset(id: number) {
  localStorage.setItem(KEY, String(id))
  listeners.forEach((notify) => notify())
}

export function useDatasets() {
  return useQuery({
    queryKey: ['datasets'],
    queryFn: () => unwrap(api.GET('/api/datasets', { params: { query: { limit: 200 } } })),
  })
}
