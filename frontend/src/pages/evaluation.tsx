import { useQuery } from '@tanstack/react-query'
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api, ApiError, unwrap } from '@/api/client'
import { BarList } from '@/components/bar-list'
import { Empty, ErrorState, Loading, PageHeader } from '@/components/states'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { useRules } from '@/lib/case-queries'
import { detectorLabel } from '@/lib/cases'
import { useSelectedDataset } from '@/lib/dataset'
import { KS, type Metrics, ranked } from '@/lib/evaluation'
import { moneyShort, number, percent } from '@/lib/format'

const SERIES = [
  { key: 'weighted', name: 'Weighted ranking', color: 'var(--chart-1)' },
  { key: 'union', name: 'Every flag, unranked', color: 'var(--chart-2)' },
] as const

function Section({ title, description, children }: { title: string; description?: string; children: React.ReactNode }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>{title}</CardTitle>
        {description && <CardDescription>{description}</CardDescription>}
      </CardHeader>
      <CardContent>{children}</CardContent>
    </Card>
  )
}

function Ranking({ combined }: { combined: Metrics['combined'] }) {
  const data = KS.map((k) => ({ k: `Top ${k}`, weighted: combined.weighted[`precision@${k}`], union: combined.union[`precision@${k}`] }))
  const axis = { stroke: 'var(--border)', tick: { fill: 'var(--muted-foreground)', fontSize: 12 }, tickLine: false }
  return (
    <div className="grid gap-4">
      <ResponsiveContainer width="100%" height={240}>
        <BarChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: 0 }} barGap={2}>
          <CartesianGrid vertical={false} stroke="var(--border)" />
          <XAxis dataKey="k" {...axis} />
          <YAxis domain={[0, 1]} tickFormatter={percent} width={44} {...axis} axisLine={false} />
          <Tooltip
            formatter={(value) => percent(Number(value))}
            contentStyle={{ background: 'var(--popover)', border: '1px solid var(--border)', borderRadius: 8 }}
            itemStyle={{ color: 'var(--popover-foreground)' }}
            cursor={{ fill: 'var(--muted)' }}
          />
          <Legend itemSorter={null} formatter={(name) => <span className="text-sm text-foreground">{name}</span>} />
          {SERIES.map((s) => (
            <Bar key={s.key} dataKey={s.key} name={s.name} fill={s.color} radius={[4, 4, 0, 0]} isAnimationActive={false} />
          ))}
        </BarChart>
      </ResponsiveContainer>
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Reviewing the</TableHead>
            <TableHead className="text-right">Real, weighted</TableHead>
            <TableHead className="text-right">Real, unranked</TableHead>
            <TableHead className="text-right">$ found, weighted</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {KS.map((k) => (
            <TableRow key={k}>
              <TableCell>Top {k}</TableCell>
              <TableCell className="text-right tabular-nums">{percent(combined.weighted[`precision@${k}`])}</TableCell>
              <TableCell className="text-right tabular-nums">{percent(combined.union[`precision@${k}`])}</TableCell>
              <TableCell className="text-right tabular-nums">{moneyShort(combined.weighted[`dollars@${k}`])}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  )
}

function Weights() {
  const rules = useRules()
  const weights = useQuery({ queryKey: ['weights'], queryFn: () => unwrap(api.GET('/api/eval/weights')) })
  if (weights.isPending) return <Loading />
  if (weights.error) return <ErrorState error={weights.error} />
  if (weights.data.length === 0) return <p className="text-sm text-muted-foreground">Run an analysis first.</p>
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>Check</TableHead>
          <TableHead className="text-right">Starting weight</TableHead>
          <TableHead className="text-right">Confirmed</TableHead>
          <TableHead className="text-right">Dismissed</TableHead>
          <TableHead className="text-right">Next analysis uses</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {[...weights.data].sort((a, b) => a.detector_name.localeCompare(b.detector_name, undefined, { numeric: true })).map((w) => (
          <TableRow key={w.detector_name}>
            <TableCell className="whitespace-normal">{detectorLabel(w.detector_name, rules)}</TableCell>
            <TableCell className="text-right tabular-nums">{w.base.toFixed(2)}</TableCell>
            <TableCell className="text-right tabular-nums">{number(w.confirmed)}</TableCell>
            <TableCell className="text-right tabular-nums">{number(w.dismissed)}</TableCell>
            <TableCell className={`text-right tabular-nums ${w.weight === w.base ? '' : 'font-medium'}`}>{w.weight.toFixed(2)}</TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  )
}

export function EvaluationPage() {
  const [datasetId] = useSelectedDataset()
  const rules = useRules()
  const result = useQuery({
    queryKey: ['eval', datasetId],
    enabled: datasetId !== null,
    queryFn: () => unwrap(api.GET('/api/eval/{dataset_id}', { params: { path: { dataset_id: datasetId! } } })),
  })
  const notScored = result.error instanceof ApiError && result.error.status === 404
  const m = result.data?.metrics as Metrics | undefined
  const detectors = m ? ranked(m.detectors) : []

  return (
    <>
      <PageHeader title="Evaluation" description="How well LedgerIQ finds anomalies we planted on purpose, so the numbers can be checked." />
      <div className="grid gap-4">
        {datasetId === null || notScored ? (
          <Empty title="This dataset can't be scored">
            <p className="max-w-md text-sm text-muted-foreground">
              Scoring needs to know which transactions are really anomalies. Pick the demo company or the VynFi benchmark, and run its analysis.
            </p>
          </Empty>
        ) : result.isPending ? (
          <Loading />
        ) : result.error ? (
          <ErrorState error={result.error} />
        ) : (
          <>
            <Section
              title="Does the ranking put real problems first?"
              description={`${number(m!.planted)} planted anomalies. "Real" is the share of cases in the top k that were planted. Unranked lists every flag in no particular order, as a plain set of rules would.`}
            >
              <Ranking combined={m!.combined} />
            </Section>
            <Section
              title="Each check on its own"
              description="The bars show the share of all planted anomalies each check found (recall): no check finds them all, which is why they run together. The table also shows how many of its flags were real (precision). A check that flags fewer than k cases can't fill its top k."
            >
              <div className="grid gap-6">
                <BarList bars={detectors.map(([name, s]) => ({ name, label: detectorLabel(name, rules), value: s.recall, display: percent(s.recall), note: `${number(s.flagged)} flagged` }))} />
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Check</TableHead>
                      <TableHead className="text-right">Flagged</TableHead>
                      <TableHead className="text-right">Precision</TableHead>
                      <TableHead className="text-right">Recall</TableHead>
                      {KS.map((k) => (
                        <TableHead key={k} className="text-right">
                          Real in top {k}
                        </TableHead>
                      ))}
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {detectors.map(([name, s]) => (
                      <TableRow key={name}>
                        <TableCell className="min-w-40 whitespace-normal">{detectorLabel(name, rules)}</TableCell>
                        <TableCell className="text-right tabular-nums">{number(s.flagged)}</TableCell>
                        <TableCell className="text-right tabular-nums">{percent(s.precision)}</TableCell>
                        <TableCell className="text-right tabular-nums">{percent(s.recall)}</TableCell>
                        {KS.map((k) => (
                          <TableCell key={k} className="text-right tabular-nums">
                            {percent(s[`precision@${k}`])}
                          </TableCell>
                        ))}
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>
            </Section>
          </>
        )}
        <Section title="What reviewers taught it" description="Each Confirm raises the weight of every check behind the case, each Dismiss lowers it. One decision moves it by at most a sixth, and a weight never drops below a quarter of where it started.">
          <Weights />
        </Section>
        <Section title="At scale" description="VynFi journal entries, 1M version, measured on 8 Dec 2026 (see docs/benchmarks.md).">
          <dl className="grid grid-cols-2 gap-4 sm:grid-cols-4">
            {[
              ['Ledger lines', '661,803'],
              ['Full analysis', '14 s'],
              ['Peak memory', '1.9 GB'],
              ['Cases built', '12,202'],
            ].map(([label, value]) => (
              <div key={label}>
                <dt className="text-xs text-muted-foreground">{label}</dt>
                <dd className="text-2xl font-semibold tabular-nums">{value}</dd>
              </div>
            ))}
          </dl>
        </Section>
      </div>
    </>
  )
}
