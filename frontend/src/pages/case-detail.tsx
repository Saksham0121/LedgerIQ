import { useQuery } from '@tanstack/react-query'
import { ArrowLeft } from 'lucide-react'
import { useEffect } from 'react'
import { Link, useLocation, useParams } from 'react-router'
import { api, unwrap } from '@/api/client'
import { BarList } from '@/components/bar-list'
import { DetectorBadges, SeverityBadge, StatusBadge } from '@/components/case-badges'
import { CaseReview } from '@/components/case-review'
import { MatchedPair } from '@/components/matched-pair'
import { ErrorState, Loading, PageHeader } from '@/components/states'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { useRules } from '@/lib/case-queries'
import { type CaseDetail, caseTitle, describeHit, detectorLabel, entityName, fieldValue, type Finding, hitFacts, type Rules, shapBars, strongestHits, TXN_FIELDS } from '@/lib/cases'
import { selectDataset } from '@/lib/dataset'
import { money, number } from '@/lib/format'
import { useTitle } from '@/lib/use-title'

// shortcut: a case can hold hundreds of transactions; show the riskiest, page them if reviewers ask for the rest.
const MAX_ROWS = 100
const MAX_PAIRS = 10
const COLUMNS = ['ID', 'Date', 'Vendor', 'Employee', 'Merchant', 'Account', 'Amount']

function Explanation({ explanation: e }: { explanation: NonNullable<CaseDetail['explanation']> }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>What happened</CardTitle>
        <CardDescription>Written by AI from the facts on this page · {e.confidence} confidence</CardDescription>
      </CardHeader>
      <CardContent className="grid gap-4">
        <p>{e.explanation}</p>
        <div className="grid gap-4 md:grid-cols-2">
          <Points title="Why it was flagged" points={e.why_flagged} />
          <Points title="Possible innocent reasons" points={e.possible_innocent_reasons} />
        </div>
        <div className="rounded-lg bg-muted p-3">
          <h3 className="font-medium">Suggested next step</h3>
          <p className="mt-1">{e.suggested_next_step}</p>
        </div>
      </CardContent>
    </Card>
  )
}

function Points({ title, points }: { title: string; points: string[] }) {
  return (
    <div>
      <h3 className="font-medium">{title}</h3>
      <ul className="mt-1 list-disc space-y-1 pl-4 text-muted-foreground">
        {points.map((p) => (
          <li key={p}>{p}</li>
        ))}
      </ul>
    </div>
  )
}

function Evidence({ findings, rules }: { findings: Finding[]; rules: Rules }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>What the checks found</CardTitle>
        {findings.length > 1 && <CardDescription>The strongest hit of each check.</CardDescription>}
      </CardHeader>
      <CardContent>
        <dl className="divide-y">
          {strongestHits(findings).map((hit) => (
            <div key={hit.detector_name} className="py-3 first:pt-0 last:pb-0">
              <dt className="flex items-center gap-2 font-medium">
                {detectorLabel(hit.detector_name, rules)} <Badge variant="outline">{hit.detector_name}</Badge>
              </dt>
              <dd className="mt-1 text-muted-foreground">{describeHit(hit, rules)}</dd>
              <dd className="mt-1 flex flex-wrap gap-x-4">
                {hitFacts(hit).map((f) => (
                  <span key={f.label}>
                    <span className="text-muted-foreground">{f.label}:</span> {f.value}
                  </span>
                ))}
              </dd>
            </div>
          ))}
        </dl>
      </CardContent>
    </Card>
  )
}

function ShapChart({ findings }: { findings: Finding[] }) {
  const finding = findings.find((f) => f.hits.some((h) => h.detector_name === 'isolation_forest'))
  const hit = finding?.hits.find((h) => h.detector_name === 'isolation_forest')
  if (!finding || !hit) return null
  return (
    <Card>
      <CardHeader>
        <CardTitle>Why the ML model found it unusual</CardTitle>
        <CardDescription>For {finding.txn_id}. A longer bar pushed the score further towards "unusual" (SHAP value).</CardDescription>
      </CardHeader>
      <CardContent>
        <BarList bars={shapBars(hit).map((b) => ({ ...b, display: b.value.toFixed(2) }))} />
      </CardContent>
    </Card>
  )
}

function Transactions({ findings, rules }: { findings: Finding[]; rules: Rules }) {
  const shown = findings.slice(0, MAX_ROWS)
  const columns = TXN_FIELDS.filter((f) => COLUMNS.includes(f.label) && shown.some((s) => s.transaction && fieldValue(s.transaction, f)))
  return (
    <Card>
      <CardHeader>
        <CardTitle>Transactions in this case</CardTitle>
        {findings.length > MAX_ROWS && <CardDescription>The {MAX_ROWS} riskiest of {number(findings.length)}.</CardDescription>}
      </CardHeader>
      <CardContent>
        <Table>
          <TableHeader>
            <TableRow>
              {columns.map((c) => (
                <TableHead key={c.label} className={c.money ? 'text-right' : undefined}>
                  {c.label}
                </TableHead>
              ))}
              <TableHead>Found by</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {shown.map((f) => (
              <TableRow key={f.txn_id}>
                {columns.map((c) => {
                  const value = f.transaction && fieldValue(f.transaction, c)
                  return (
                    <TableCell key={c.label} className={c.money ? 'text-right tabular-nums' : undefined}>
                      {value === null ? '–' : c.money ? money(Number(value), 2) : value}
                    </TableCell>
                  )
                })}
                <TableCell className="min-w-48 whitespace-normal">
                  <DetectorBadges detectors={f.detectors} rules={rules} />
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </CardContent>
    </Card>
  )
}

export function CaseDetailPage() {
  const caseId = Number(useParams().id)
  const back = `/findings${useLocation().state?.search ?? ''}` // the list's filters, when we came from there
  const rules = useRules()
  const detail = useQuery({
    queryKey: ['case', caseId],
    queryFn: async () => (await unwrap(api.GET('/api/cases/{case_id}', { params: { path: { case_id: caseId } } }))) as unknown as CaseDetail,
  })

  useTitle(detail.data ? caseTitle({ ...detail.data, title: detail.data.explanation?.title }, rules) : 'Case')

  // A case opened from a link may belong to another dataset than the one picked in the header.
  const datasetId = detail.data?.dataset_id
  useEffect(() => {
    if (datasetId) selectDataset(datasetId)
  }, [datasetId])

  const backLink = (
    <Link to={back} className="mb-4 inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground">
      <ArrowLeft className="size-4" aria-hidden /> Findings
    </Link>
  )
  if (detail.isPending) return <>{backLink}<Loading /></>
  if (detail.error) return <>{backLink}<PageHeader title="Case" /><ErrorState error={detail.error} /></>

  const c = detail.data
  const name = entityName(c)
  const pairs = c.findings.filter((f) => f.transaction && f.matched.length > 0)
  const stats = [
    ['Risk score', c.risk_score.toFixed(1)],
    ['Money at risk', money(Number(c.exposure), 2)],
    ['Transactions', number(c.findings.length)],
  ]
  return (
    <>
      {backLink}
      <div className="mb-6">
        <h1 className="text-2xl font-semibold tracking-tight">{caseTitle({ ...c, title: c.explanation?.title }, rules)}</h1>
        <div className="mt-2 flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
          <SeverityBadge severity={c.severity} />
          <StatusBadge status={c.status} />
          {name ? `${name} (${c.entity})` : c.entity} · {c.department ?? 'No department'}
        </div>
        <dl className="mt-4 flex flex-wrap gap-x-10 gap-y-3">
          {stats.map(([label, value]) => (
            <div key={label}>
              <dt className="text-xs text-muted-foreground">{label}</dt>
              <dd className="text-2xl font-semibold">{value}</dd>
            </div>
          ))}
        </dl>
      </div>
      <div className="grid gap-4">
        <CaseReview c={c} rules={rules} />
        {c.explanation ? (
          <Explanation explanation={c.explanation} />
        ) : (
          <p className="text-sm text-muted-foreground">No AI explanation for this case yet. After each analysis, AI explains the 50 riskiest cases.</p>
        )}
        <div className="grid items-start gap-4 lg:grid-cols-[repeat(auto-fit,minmax(24rem,1fr))]">
          <Evidence findings={c.findings} rules={rules} />
          <ShapChart findings={c.findings} />
        </div>
        {pairs.slice(0, MAX_PAIRS).map((f) => (
          <MatchedPair key={f.txn_id} flagged={f.transaction!} matched={f.matched} />
        ))}
        {pairs.length > MAX_PAIRS && (
          <p className="text-sm text-muted-foreground">{number(pairs.length - MAX_PAIRS)} more matched transactions are not shown.</p>
        )}
        <Transactions findings={c.findings} rules={rules} />
      </div>
    </>
  )
}
