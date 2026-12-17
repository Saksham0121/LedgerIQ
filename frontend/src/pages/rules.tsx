import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, unwrap } from '@/api/client'
import { SeverityBadge } from '@/components/case-badges'
import { Empty, ErrorState, Loading, PageHeader } from '@/components/states'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { useRules } from '@/lib/case-queries'
import { detectorLabel } from '@/lib/cases'
import { useDatasets, useSelectedDataset } from '@/lib/dataset'
import { number } from '@/lib/format'
import { useRole } from '@/lib/session'

function Suppressions() {
  const { canReview } = useRole()
  const rules = useRules()
  const queryClient = useQueryClient()
  const list = useQuery({ queryKey: ['suppressions'], queryFn: () => unwrap(api.GET('/api/suppressions')) })
  const remove = useMutation({
    mutationFn: (id: number) => unwrap(api.DELETE('/api/suppressions/{suppression_id}', { params: { path: { suppression_id: id } } })),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['suppressions'] }),
  })
  return (
    <Card>
      <CardHeader>
        <CardTitle>Not flagged any more</CardTitle>
        <CardDescription>Vendors and employees a reviewer asked not to flag for a pattern. Applies from the next analysis on.</CardDescription>
      </CardHeader>
      <CardContent>
        {list.isPending ? (
          <Loading />
        ) : list.error ? (
          <ErrorState error={list.error} />
        ) : list.data.length === 0 ? (
          <p className="text-sm text-muted-foreground">None. Add one from a case page with "Don't flag … again".</p>
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Vendor or employee</TableHead>
                <TableHead>Pattern</TableHead>
                <TableHead>Added by</TableHead>
                {canReview && (
                  <TableHead>
                    <span className="sr-only">Actions</span>
                  </TableHead>
                )}
              </TableRow>
            </TableHeader>
            <TableBody>
              {list.data.map((s) => (
                <TableRow key={s.id}>
                  <TableCell className="font-medium">{s.entity}</TableCell>
                  <TableCell>{detectorLabel(s.pattern, rules)}</TableCell>
                  <TableCell className="text-muted-foreground">{s.created_by ?? '–'}</TableCell>
                  {canReview && (
                    <TableCell className="text-right">
                      <Button variant="outline" size="sm" disabled={remove.isPending} onClick={() => remove.mutate(s.id)}>
                        Flag again
                      </Button>
                    </TableCell>
                  )}
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
        {remove.error && <ErrorState error={remove.error} />}
      </CardContent>
    </Card>
  )
}

export function RulesPage() {
  const [datasetId] = useSelectedDataset()
  const dataset = useDatasets().data?.items.find((d) => d.id === datasetId)
  const { isAdmin } = useRole()
  const queryClient = useQueryClient()
  const rules = useQuery({
    queryKey: ['rules', datasetId],
    queryFn: () => unwrap(api.GET('/api/rules', { params: { query: datasetId === null ? {} : { dataset_id: datasetId } } })),
  })
  const toggle = useMutation({
    mutationFn: ({ id, enabled }: { id: number; enabled: boolean }) =>
      unwrap(api.PATCH('/api/rules/{rule_id}', { params: { path: { rule_id: id } }, body: { enabled } })),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['rules'] }),
  })

  const counted = rules.data?.some((r) => r.hits !== null)
  return (
    <>
      <PageHeader title="Rules" description="The checks every analysis runs. Statistics and machine learning run alongside them." />
      <div className="grid gap-4">
        {rules.isPending ? (
          <Loading />
        ) : rules.error ? (
          <ErrorState error={rules.error} />
        ) : rules.data.length === 0 ? (
          <Empty title="No rules yet" />
        ) : (
          <Card>
            <CardHeader>
              <CardDescription>
                {counted ? `Hits are from the last analysis of ${dataset?.name ?? 'the picked dataset'}.` : 'Run an analysis on the picked dataset to see how often each rule fires.'}
                {!isAdmin && ' Only admins can switch rules on or off.'}
              </CardDescription>
            </CardHeader>
            <CardContent>
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>On</TableHead>
                    <TableHead>Rule</TableHead>
                    <TableHead>Severity</TableHead>
                    <TableHead>Needs</TableHead>
                    {counted && <TableHead className="text-right">Hits</TableHead>}
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {rules.data.map((r) => {
                    const title = r.title ?? r.name
                    return (
                      <TableRow key={r.id} className={r.enabled ? undefined : 'text-muted-foreground'}>
                        <TableCell>
                          {isAdmin ? (
                            <input
                              type="checkbox"
                              role="switch"
                              aria-label={`Run "${title}"`}
                              checked={r.enabled}
                              disabled={toggle.isPending}
                              onChange={(e) => toggle.mutate({ id: r.id, enabled: e.target.checked })}
                              className="size-4 accent-primary"
                            />
                          ) : (
                            <span>{r.enabled ? 'Yes' : 'No'}</span>
                          )}
                        </TableCell>
                        <TableCell className="min-w-72 whitespace-normal">
                          <span className="flex flex-wrap items-center gap-2 font-medium">
                            {title}
                            <Badge variant="outline">{r.name}</Badge>
                            {r.is_custom && <Badge variant="secondary">Custom</Badge>}
                          </span>
                          {r.description && <p className="mt-0.5 text-xs text-muted-foreground">{r.description}</p>}
                        </TableCell>
                        <TableCell>
                          <SeverityBadge severity={r.severity} />
                        </TableCell>
                        <TableCell className="whitespace-normal">
                          <span className="flex flex-wrap gap-1">
                            {r.requires.map((c) => (
                              <code key={c} className="rounded bg-muted px-1 py-0.5 text-xs">
                                {c}
                              </code>
                            ))}
                          </span>
                        </TableCell>
                        {counted && <TableCell className="text-right tabular-nums">{r.hits === null ? '–' : number(r.hits ?? 0)}</TableCell>}
                      </TableRow>
                    )
                  })}
                </TableBody>
              </Table>
              {toggle.error && <ErrorState error={toggle.error} />}
            </CardContent>
          </Card>
        )}
        <Suppressions />
      </div>
    </>
  )
}
