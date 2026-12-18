import { useQuery } from '@tanstack/react-query'
import { Link, useParams } from 'react-router'
import { api, unwrap } from '@/api/client'
import { runAnalysis, useStartJob } from '@/components/job-actions'
import { ErrorState, Loading, PageHeader } from '@/components/states'
import { Badge } from '@/components/ui/badge'
import { Button, buttonVariants } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { kindLabel, number, sentence } from '@/lib/format'
import { qualityIssues, type QualityReport } from '@/lib/quality'
import { useRole } from '@/lib/session'

const SEVERITY = { high: 'destructive', medium: 'secondary', info: 'outline' } as const

function Metric({ label, value }: { label: string; value?: number }) {
  return (
    <div>
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="text-lg font-semibold tabular-nums">{number(value ?? 0)}</dd>
    </div>
  )
}

export function DataQualityPage() {
  const datasetId = Number(useParams().id)
  const analyze = useStartJob(runAnalysis)
  const { canReview } = useRole()
  const report = useQuery({
    queryKey: ['quality', datasetId],
    queryFn: async () =>
      (await unwrap(api.GET('/api/datasets/{dataset_id}/quality', { params: { path: { dataset_id: datasetId } } }))) as QualityReport,
  })

  const run = (
    <Button onClick={() => analyze.mutate(datasetId)} disabled={analyze.isPending}>
      {report.data?.status === 'analyzed' ? 'Re-run analysis' : 'Run analysis'}
    </Button>
  )
  const header = <PageHeader title="Data quality" description="What we found while loading the data, before any analysis." actions={canReview && report.data && run} />

  if (report.isPending) return <>{header}<Loading /></>
  if (report.error)
    return (
      <>
        {header}
        <ErrorState error={report.error} action={<Link className={buttonVariants({ variant: 'outline', size: 'sm' })} to="/datasets">Back to datasets</Link>} />
      </>
    )

  const issues = qualityIssues(report.data)
  return (
    <>
      {header}
      {analyze.error && <ErrorState error={analyze.error} />}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {Object.entries(report.data.files).map(([kind, r]) => (
          <Card key={kind}>
            <CardHeader>
              <CardTitle>{kindLabel(kind)}</CardTitle>
              <CardDescription className="truncate">{r.file}</CardDescription>
            </CardHeader>
            <CardContent>
              <dl className="grid grid-cols-2 gap-3">
                <Metric label="Rows read" value={r.rows_read} />
                <Metric label="Rows loaded" value={r.rows_written} />
                <Metric label="Rows dropped" value={r.rows_dropped} />
                <Metric label="Duplicates" value={r.exact_duplicate_rows} />
              </dl>
            </CardContent>
          </Card>
        ))}
      </div>
      <h2 className="mt-8 mb-3 text-lg font-semibold">Issues</h2>
      {issues.length === 0 ? (
        <p className="rounded-lg border p-4 text-sm text-muted-foreground">No issues found: every row loaded cleanly.</p>
      ) : (
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Severity</TableHead>
              <TableHead>File</TableHead>
              <TableHead>Issue</TableHead>
              <TableHead>Detail</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {issues.map((i) => (
              <TableRow key={`${i.file}-${i.issue}`}>
                <TableCell>
                  <Badge variant={SEVERITY[i.severity]}>{sentence(i.severity)}</Badge>
                </TableCell>
                <TableCell>{kindLabel(i.file)}</TableCell>
                <TableCell className="min-w-40 whitespace-normal">{i.issue}</TableCell>
                <TableCell className="max-w-md text-xs whitespace-normal text-muted-foreground">{i.detail}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
    </>
  )
}
