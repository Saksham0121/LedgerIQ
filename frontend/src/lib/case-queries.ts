import { useQuery } from '@tanstack/react-query'
import { api, unwrap } from '@/api/client'
import type { Overview, Rules } from '@/lib/cases'

export function useOverview(datasetId: number | null) {
  return useQuery({
    queryKey: ['overview', datasetId],
    enabled: datasetId !== null,
    queryFn: async () =>
      (await unwrap(api.GET('/api/datasets/{dataset_id}/overview', { params: { path: { dataset_id: datasetId! } } }))) as Overview,
  })
}

export function useRules(): Rules {
  const { data } = useQuery({ queryKey: ['rules'], queryFn: () => unwrap(api.GET('/api/rules')) })
  return new Map(data?.map((r) => [r.name, r]))
}
