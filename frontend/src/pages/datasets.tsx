import { Database, Play, Upload } from 'lucide-react'
import { Link } from 'react-router'
import type { Schemas } from '@/api/client'
import { loadDemo, runAnalysis, useStartJob } from '@/components/job-actions'
import { Empty, ErrorState, Loading, PageHeader } from '@/components/states'
import { Badge } from '@/components/ui/badge'
import { Button, buttonVariants } from '@/components/ui/button'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { useDatasets } from '@/lib/dataset'
import { useRole } from '@/lib/session'
import { date, number, sentence } from '@/lib/format'

type Dataset = Schemas['DatasetSummary']

const STATUS_VARIANT: Record<string, 'default' | 'secondary' | 'destructive' | 'outline'> = {
  analyzed: 'default',
  ready: 'secondary',
  failed: 'destructive',
}

function rows(dataset: Dataset) {
  return Object.entries(dataset.row_counts as Record<string, number>)
    .filter(([kind]) => kind !== 'labels')
    .reduce((sum, [, count]) => sum + count, 0)
}

function RowActions({ dataset }: { dataset: Dataset }) {
  const analyze = useStartJob(runAnalysis)
  const { canReview } = useRole() // viewers (like the demo login) only read
  const link = buttonVariants({ variant: 'outline', size: 'sm' })
  const loaded = dataset.status === 'ready' || dataset.status === 'analyzed'
  return (
    <div className="flex flex-wrap justify-end gap-2">
      {canReview && (dataset.status === 'uploaded' || (dataset.status === 'failed' && dataset.files.length > 0)) && (
        <Link className={link} to={`/datasets/${dataset.id}/mapping`}>
          Map columns
        </Link>
      )}
      {canReview && dataset.files.length > 0 && (
        <Link className={link} to={`/datasets/upload?dataset=${dataset.id}`}>
          Add file
        </Link>
      )}
      {loaded && (
        <Link className={link} to={`/datasets/${dataset.id}/quality`}>
          Data quality
        </Link>
      )}
      {canReview && loaded && (
        <Button size="sm" onClick={() => analyze.mutate(dataset.id)} disabled={analyze.isPending}>
          <Play /> {dataset.status === 'analyzed' ? 'Re-run analysis' : 'Run analysis'}
        </Button>
      )}
      {analyze.error && <span className="w-full text-right text-xs text-destructive">{analyze.error.message}</span>}
    </div>
  )
}

export function DatasetsPage() {
  const datasets = useDatasets()
  const demo = useStartJob(loadDemo)
  const { canReview } = useRole()

  const actions = canReview && (
    <>
      <Link className={buttonVariants({ variant: 'outline' })} to="/datasets/upload">
        <Upload /> Upload
      </Link>
      <Button onClick={() => demo.mutate(undefined)} disabled={demo.isPending}>
        <Database /> {demo.isPending ? 'Starting…' : 'Load demo data'}
      </Button>
    </>
  )

  return (
    <>
      <PageHeader title="Datasets" description="Upload a GL or expense export, or load the demo company." actions={actions} />
      {demo.error && <ErrorState error={demo.error} />}
      {datasets.isPending ? (
        <Loading />
      ) : datasets.error ? (
        <ErrorState error={datasets.error} action={<Button variant="outline" size="sm" onClick={() => datasets.refetch()}>Try again</Button>} />
      ) : datasets.data.items.length === 0 ? (
        <Empty title="No datasets yet">
          <p className="text-sm text-muted-foreground">Upload a file, or load the demo data to try LedgerIQ in a minute.</p>
        </Empty>
      ) : (
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Name</TableHead>
              <TableHead>Status</TableHead>
              <TableHead className="text-right">Rows</TableHead>
              <TableHead>Created</TableHead>
              <TableHead>
                <span className="sr-only">Actions</span>
              </TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {datasets.data.items.map((d) => (
              <TableRow key={d.id}>
                <TableCell className="max-w-72 truncate font-medium">{d.name}</TableCell>
                <TableCell>
                  <Badge variant={STATUS_VARIANT[d.status] ?? 'outline'}>{sentence(d.status)}</Badge>
                </TableCell>
                <TableCell className="text-right tabular-nums">{number(rows(d))}</TableCell>
                <TableCell>{date(d.created_at)}</TableCell>
                <TableCell>
                  <RowActions dataset={d} />
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
    </>
  )
}
