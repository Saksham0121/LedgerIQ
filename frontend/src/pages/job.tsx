import { useQuery, useQueryClient } from '@tanstack/react-query'
import { CheckCircle2, XCircle } from 'lucide-react'
import { useEffect } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { api, ApiError, unwrap } from '@/api/client'
import { runAnalysis, useStartJob } from '@/components/job-actions'
import { ErrorState, Loading, PageHeader } from '@/components/states'
import { Button, buttonVariants } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Progress } from '@/components/ui/progress'

const TITLES: Record<string, string> = { ingest: 'Loading the data', analyze: 'Running the analysis' }
const done = (status?: string) => status === 'finished' || status === 'failed'

export function JobPage() {
  const jobId = Number(useParams().id)
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const analyze = useStartJob(runAnalysis)
  const job = useQuery({
    queryKey: ['job', jobId],
    queryFn: () => unwrap(api.GET('/api/jobs/{job_id}', { params: { path: { job_id: jobId } } })),
    refetchInterval: ({ state }) => {
      const noSuchJob = state.error instanceof ApiError && state.error.status >= 400 && state.error.status < 500
      return done(state.data?.status) || noSuchJob ? false : 1000
    },
    staleTime: 0,
  })
  const data = job.data

  useEffect(() => {
    if (!done(data?.status)) return
    queryClient.invalidateQueries({ predicate: (query) => query.queryKey[0] !== 'job' }) // every number may have changed
    if (data?.type === 'analyze' && data.status === 'finished') {
      const timer = setTimeout(() => navigate('/', { replace: true }), 800) // let the bar show 100% first
      return () => clearTimeout(timer)
    }
  }, [data?.status, data?.type, navigate, queryClient])

  if (job.isPending) return <Loading />
  if (job.error) return <><PageHeader title="Job" /><ErrorState error={job.error} /></>

  const failed = data!.status === 'failed'
  const finished = data!.status === 'finished'
  const progress = finished ? 100 : data!.progress

  return (
    <>
      <PageHeader title={TITLES[data!.type] ?? 'Working'} />
      <Card className="max-w-xl">
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            {finished && <CheckCircle2 className="size-5 text-emerald-600" aria-hidden />}
            {failed && <XCircle className="size-5 text-destructive" aria-hidden />}
            {failed ? 'This job failed' : finished ? 'Done' : data!.status === 'queued' ? 'Waiting for a worker…' : 'Working…'}
          </CardTitle>
        </CardHeader>
        <CardContent className="grid gap-4">
          <div className="flex items-center gap-3">
            <Progress value={progress} aria-label="Job progress" className="flex-1" />
            <span className="w-10 text-right text-sm tabular-nums">{progress}%</span>
          </div>
          {data!.note && <p className="text-sm text-muted-foreground">{data!.note}</p>}
          {failed && <ErrorState error={new Error(data!.error ?? 'Unknown error')} />}
          <div className="flex flex-wrap gap-2">
            {finished && data!.type === 'ingest' && (
              <>
                <Button onClick={() => analyze.mutate(data!.dataset_id)} disabled={analyze.isPending}>
                  Run analysis
                </Button>
                <Link className={buttonVariants({ variant: 'outline' })} to={`/datasets/${data!.dataset_id}/quality`}>
                  View data quality
                </Link>
              </>
            )}
            {failed && (
              <Link className={buttonVariants({ variant: 'outline' })} to="/datasets">
                Back to datasets
              </Link>
            )}
          </div>
          {analyze.error && <ErrorState error={analyze.error} />}
        </CardContent>
      </Card>
    </>
  )
}
