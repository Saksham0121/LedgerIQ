import { useMutation } from '@tanstack/react-query'
import { Download } from 'lucide-react'
import { api, ApiError, unwrap } from '@/api/client'
import { Button } from '@/components/ui/button'
import { fileNameFrom } from '@/lib/download'

type Format = 'xlsx' | 'pdf'
const LABEL: Record<Format, string> = { xlsx: 'Excel', pdf: 'PDF' }
const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms))

/** Start the export job, wait for it, then save the file. A plain link would not carry the login. */
async function exportDataset(datasetId: number, format: Format) {
  const { job_id } = await unwrap(api.POST('/api/datasets/{dataset_id}/export', { params: { path: { dataset_id: datasetId } }, body: { format } }))
  for (let waited = 0; ; waited += 1) {
    const job = await unwrap(api.GET('/api/jobs/{job_id}', { params: { path: { job_id } } }))
    if (job.status === 'finished') break
    if (job.status === 'failed') throw new ApiError(job.error ?? 'The export failed', 500)
    if (waited > 600) throw new ApiError('The export is taking too long; try again later', 504)
    await sleep(1000)
  }
  const { data, response } = await api.GET('/api/exports/{job_id}', { params: { path: { job_id } }, parseAs: 'blob' })
  if (!response.ok || !data) throw new ApiError('The file could not be downloaded', response.status)
  const link = document.createElement('a')
  link.href = URL.createObjectURL(data)
  link.download = fileNameFrom(response.headers.get('content-disposition')) ?? `ledgeriq.${format}`
  link.click()
  setTimeout(() => URL.revokeObjectURL(link.href), 1000)
}

export function ExportButtons({ datasetId }: { datasetId: number }) {
  const run = useMutation({ mutationFn: (format: Format) => exportDataset(datasetId, format) })
  return (
    <div className="flex flex-wrap items-center gap-2">
      {(['xlsx', 'pdf'] as const).map((format) => (
        <Button key={format} variant="outline" size="sm" disabled={run.isPending} onClick={() => run.mutate(format)}>
          <Download aria-hidden />
          {run.isPending && run.variables === format ? `Preparing ${LABEL[format]}…` : `Export ${LABEL[format]}`}
        </Button>
      ))}
      {run.error && (
        <p role="alert" className="w-full text-sm text-destructive">
          {run.error.message}
        </p>
      )}
    </div>
  )
}
