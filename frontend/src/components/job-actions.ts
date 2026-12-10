import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useNavigate } from 'react-router'
import { api, unwrap } from '@/api/client'
import { selectDataset } from '@/lib/dataset'

/** Starts a job (demo load, ingest, analysis) and opens its progress page. */
export function useStartJob<A>(start: (arg: A) => Promise<{ dataset_id: number; job_id: number }>) {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: start,
    onSuccess: ({ dataset_id, job_id }) => {
      selectDataset(dataset_id)
      queryClient.invalidateQueries({ queryKey: ['datasets'] })
      navigate(`/jobs/${job_id}`)
    },
  })
}

export const loadDemo = () => unwrap(api.POST('/api/datasets/demo'))

export const runAnalysis = (datasetId: number) =>
  unwrap(api.POST('/api/datasets/{dataset_id}/analyze', { params: { path: { dataset_id: datasetId } } }))
