import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { ArrowDown, ArrowUp, ArrowUpDown } from 'lucide-react'
import { type FormEvent, type ReactNode, useEffect } from 'react'
import { Link, useLocation, useSearchParams } from 'react-router'
import { api, unwrap } from '@/api/client'
import { DetectorBadges, SeverityBadge, StatusBadge } from '@/components/case-badges'
import { ExportButtons } from '@/components/export-buttons'
import { Empty, ErrorState, Loading, PageHeader } from '@/components/states'
import { Button, buttonVariants } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { type CaseFilters, changeFilters, PAGE_SIZE, readFilters, SEVERITIES, STATUSES, toQuery } from '@/lib/case-filters'
import { useOverview, useRules } from '@/lib/case-queries'
import { caseTitle, detectorLabel } from '@/lib/cases'
import { useSelectedDataset } from '@/lib/dataset'
import { money, number, sentence } from '@/lib/format'

type Change = (changes: Parameters<typeof changeFilters>[1]) => void

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="grid gap-1 text-xs text-muted-foreground">
      {label}
      {children}
    </label>
  )
}

function Choice({ label, value, options, onChange }: { label: string; value?: string; options: [string, string][]; onChange: (value: string) => void }) {
  return (
    <Field label={label}>
      <select
        value={value ?? ''}
        onChange={(e) => onChange(e.target.value)}
        className="h-8 max-w-52 rounded-lg border border-input bg-background px-2 text-sm text-foreground outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
      >
        <option value="">All</option>
        {/* a link can name a value this dataset doesn't have: still show what is filtering the list */}
        {value && !options.some(([v]) => v === value) && <option value={value}>{value}</option>}
        {options.map(([v, text]) => (
          <option key={v} value={v}>
            {text}
          </option>
        ))}
      </select>
    </Field>
  )
}

function Filters({ filters, datasetId, change }: { filters: CaseFilters; datasetId: number; change: Change }) {
  const overview = useOverview(datasetId).data
  const rules = useRules()
  const typed = { entity: filters.entity ?? '', min_exposure: filters.min_exposure ?? '', max_exposure: filters.max_exposure ?? '' }
  const apply = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    change(Object.fromEntries(Object.keys(typed).map((key) => [key, String(form.get(key)).trim()])))
  }

  return (
    <div className="mb-4 flex flex-wrap items-end gap-3">
      <Choice label="Severity" value={filters.severity} options={SEVERITIES.map((s) => [s, sentence(s)])} onChange={(severity) => change({ severity })} />
      <Choice
        label="Problem type"
        value={filters.detector}
        options={(overview?.at_risk_by_detector ?? []).map((d) => [d.name, detectorLabel(d.name, rules)])}
        onChange={(detector) => change({ detector })}
      />
      <Choice
        label="Department"
        value={filters.department}
        options={(overview?.at_risk_by_department ?? []).map((d) => [d.name, d.name === 'unknown' ? 'No department' : d.name])}
        onChange={(department) => change({ department })}
      />
      <Choice label="Status" value={filters.status} options={STATUSES.map((s) => [s, sentence(s)])} onChange={(status) => change({ status })} />
      {/* typed filters apply on Enter; the key resets the boxes when the URL changes under them */}
      <form key={JSON.stringify(typed)} onSubmit={apply} className="flex flex-wrap items-end gap-3">
        <Field label="Vendor or employee ID">
          <Input name="entity" maxLength={200} placeholder="e.g. EMP-0012" defaultValue={typed.entity} className="w-36 text-foreground" />
        </Field>
        <Field label="Min $">
          <Input name="min_exposure" type="number" min={0} step="any" defaultValue={typed.min_exposure} className="w-24 text-foreground" />
        </Field>
        <Field label="Max $">
          <Input name="max_exposure" type="number" min={0} step="any" defaultValue={typed.max_exposure} className="w-24 text-foreground" />
        </Field>
        <Button type="submit" variant="outline">
          Apply
        </Button>
      </form>
    </div>
  )
}

function SortHead({ field, label, sort, change }: { field: 'risk' | 'exposure'; label: string; sort: CaseFilters['sort']; change: Change }) {
  const active = sort.replace('-', '') === field
  const descending = sort === `-${field}`
  const Icon = !active ? ArrowUpDown : descending ? ArrowDown : ArrowUp
  return (
    <TableHead className="text-right" aria-sort={active ? (descending ? 'descending' : 'ascending') : 'none'}>
      <Button variant="ghost" size="sm" className="-mr-2.5" onClick={() => change({ sort: descending ? field : `-${field}` })}>
        {label} <Icon aria-hidden />
      </Button>
    </TableHead>
  )
}

export function FindingsPage() {
  const [params, setParams] = useSearchParams()
  const { search } = useLocation()
  const [datasetId] = useSelectedDataset()
  const rules = useRules()
  const filters = readFilters(params)
  const change: Change = (changes) => setParams((current) => changeFilters(current, changes))

  // Keep the dataset in the URL so a shared link opens the same data. Picking another one clears the filters.
  const urlDataset = params.get('dataset')
  useEffect(() => {
    if (datasetId === null || urlDataset === String(datasetId)) return
    setParams(
      (current) => {
        const next = new URLSearchParams(urlDataset ? '' : current)
        next.set('dataset', String(datasetId))
        return next
      },
      { replace: true },
    )
  }, [datasetId, urlDataset, setParams])

  const query = toQuery(filters)
  const cases = useQuery({
    queryKey: ['cases', datasetId, query],
    enabled: datasetId !== null,
    queryFn: () => unwrap(api.GET('/api/cases', { params: { query: { dataset_id: datasetId!, ...query } } })),
    placeholderData: keepPreviousData, // paging and filtering keep the table on screen
  })

  const header = (
    <PageHeader
      title="Findings"
      description="Every case, riskiest first. The filters live in the link, so you can share this view."
      actions={datasetId !== null && Boolean(cases.data?.total) && <ExportButtons datasetId={datasetId} />}
    />
  )
  if (datasetId === null)
    return (
      <>
        {header}
        <Empty title="No data yet">
          <Link className={buttonVariants({ variant: 'outline' })} to="/datasets">Go to datasets</Link>
        </Empty>
      </>
    )

  const total = cases.data?.total ?? 0
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE))
  const clear = (
    <Button variant="outline" size="sm" onClick={() => setParams({ dataset: String(datasetId) })}>
      Clear filters
    </Button>
  )

  return (
    <>
      {header}
      <Filters filters={filters} datasetId={datasetId} change={change} />
      {cases.isPending ? (
        <Loading />
      ) : cases.error ? (
        <ErrorState error={cases.error} action={clear} />
      ) : cases.data.items.length === 0 ? (
        <Empty title="No cases match">{clear}</Empty>
      ) : (
        <div className={cases.isPlaceholderData ? 'opacity-60' : undefined} aria-busy={cases.isPlaceholderData}>
          <Table>
            <TableHeader>
              <TableRow>
                <SortHead field="risk" label="Risk" sort={filters.sort} change={change} />
                <TableHead>Case</TableHead>
                <TableHead>Severity</TableHead>
                <TableHead>Found by</TableHead>
                <SortHead field="exposure" label="At risk" sort={filters.sort} change={change} />
                <TableHead>Status</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {cases.data.items.map((c) => (
                <TableRow key={c.id}>
                  <TableCell className="text-right tabular-nums">{c.risk_score.toFixed(1)}</TableCell>
                  <TableCell className="min-w-64 whitespace-normal">
                    <Link to={`/cases/${c.id}`} state={{ search }} className="font-medium underline-offset-4 hover:underline">
                      {caseTitle(c, rules)}
                    </Link>
                    <p className="text-xs text-muted-foreground">
                      {c.entity} · {c.department ?? 'No department'}
                    </p>
                  </TableCell>
                  <TableCell>
                    <SeverityBadge severity={c.severity} />
                  </TableCell>
                  <TableCell className="whitespace-normal">
                    <DetectorBadges detectors={c.detectors} rules={rules} />
                  </TableCell>
                  <TableCell className="text-right tabular-nums">{money(Number(c.exposure))}</TableCell>
                  <TableCell>
                    <StatusBadge status={c.status} />
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}
      {cases.data && (
        <div className="mt-4 flex items-center justify-between gap-4 text-sm text-muted-foreground">
          <span>
            {number(total)} {total === 1 ? 'case' : 'cases'} · page {number(filters.page)} of {number(pages)}
          </span>
          <span className="flex gap-2">
            <Button variant="outline" size="sm" disabled={filters.page <= 1} onClick={() => change({ page: Math.min(filters.page - 1, pages) })}>
              Previous
            </Button>
            <Button variant="outline" size="sm" disabled={filters.page >= pages} onClick={() => change({ page: filters.page + 1 })}>
              Next
            </Button>
          </span>
        </div>
      )}
    </>
  )
}
