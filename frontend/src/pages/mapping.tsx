import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useParams } from 'react-router'
import { api, unwrap } from '@/api/client'
import { useStartJob } from '@/components/job-actions'
import { ErrorState, Loading, PageHeader } from '@/components/states'
import { Badge } from '@/components/ui/badge'
import { Button, buttonVariants } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { kindLabel, percent } from '@/lib/format'
import { type Mapping, type Suggestion, toPayload, withEdits } from '@/lib/mapping'

function confidenceVariant(confidence: number) {
  return confidence >= 0.85 ? 'default' : confidence >= 0.6 ? 'secondary' : 'outline'
}

export function MappingPage() {
  const datasetId = Number(useParams().id)
  const [edits, setEdits] = useState<Mapping>({})
  const suggestion = useQuery({
    queryKey: ['mapping-suggestion', datasetId],
    queryFn: async () =>
      (await unwrap(
        api.GET('/api/datasets/{dataset_id}/mapping-suggestion', { params: { path: { dataset_id: datasetId } } }),
      )) as Suggestion,
  })
  const confirm = useStartJob((body: Mapping) =>
    unwrap(api.POST('/api/datasets/{dataset_id}/mapping', { params: { path: { dataset_id: datasetId } }, body: { mapping: toPayload(body) } })),
  )

  const header = <PageHeader title="Map the columns" description="Check what each column in your file means. We pre-filled our best guess." />
  if (suggestion.isPending) return <>{header}<Loading /></>
  if (suggestion.error) return <>{header}<ErrorState error={suggestion.error} /></>

  // The suggestion, with the user's changes on top.
  const mapping = withEdits(suggestion.data, edits)
  const set = (kind: string, source: string, target: string) =>
    setEdits((current) => ({ ...current, [kind]: { ...current[kind], [source]: target } }))

  return (
    <>
      {header}
      <div className="grid gap-6">
        {Object.entries(suggestion.data.files).map(([kind, file]) => {
          const chosen = Object.values(mapping[kind]).filter(Boolean)
          return (
            <Card key={kind}>
              <CardHeader>
                <CardTitle>{file.file}</CardTitle>
                <CardDescription>
                  {kindLabel(kind)} · {file.columns.length} columns
                  {file.missing_required.length > 0 && <> · no match found for: {file.missing_required.join(', ')}</>}
                </CardDescription>
              </CardHeader>
              <CardContent>
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Column in your file</TableHead>
                      <TableHead>Means</TableHead>
                      <TableHead>Our confidence</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {file.columns.map((column) => {
                      const target = mapping[kind][column.source]
                      const repeated = target && chosen.filter((t) => t === target).length > 1
                      return (
                        <TableRow key={column.source}>
                          <TableCell className="font-mono text-xs">{column.source}</TableCell>
                          <TableCell>
                            <select
                              aria-label={`Meaning of ${column.source}`}
                              aria-invalid={repeated || undefined}
                              value={target}
                              onChange={(e) => set(kind, column.source, e.target.value)}
                              className="h-8 w-56 rounded-lg border border-input bg-background px-2 text-sm outline-none focus-visible:ring-3 focus-visible:ring-ring/50 aria-invalid:border-destructive"
                            >
                              <option value="">Skip this column</option>
                              {file.targets.map((t) => (
                                <option key={t} value={t}>
                                  {t}
                                </option>
                              ))}
                            </select>
                            {repeated && <span className="ml-2 text-xs text-destructive">used twice</span>}
                          </TableCell>
                          <TableCell>
                            {column.target ? (
                              <Badge variant={confidenceVariant(column.confidence)}>{percent(column.confidence)}</Badge>
                            ) : (
                              <span className="text-xs text-muted-foreground">no guess</span>
                            )}
                          </TableCell>
                        </TableRow>
                      )
                    })}
                  </TableBody>
                </Table>
              </CardContent>
            </Card>
          )
        })}
        {confirm.error && <ErrorState error={confirm.error} />}
        <div className="flex flex-wrap items-center gap-2">
          <Button onClick={() => confirm.mutate(mapping)} disabled={confirm.isPending}>
            {confirm.isPending ? 'Starting…' : 'Confirm and load the data'}
          </Button>
          <Link className={buttonVariants({ variant: 'outline' })} to={`/datasets/upload?dataset=${datasetId}`}>
            Add another file
          </Link>
          <p className="w-full text-sm text-muted-foreground">
            Vendor, employee and account lists are optional. With them, LedgerIQ can also check for things like new vendors with large payments.
          </p>
        </div>
      </div>
    </>
  )
}
