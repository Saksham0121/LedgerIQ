import type { Schemas } from '@/api/client'
import { money } from '@/lib/format'

export type CaseSummary = Schemas['CaseOut']
export type Rules = Map<string, Schemas['RuleOut']>

// These endpoints return plain dicts, so their shapes are written out here.
type AtRisk = { name: string; exposure: number; cases: number }
export type Overview = {
  dataset: { id: number; name: string; status: string }
  kpis: { transactions: number; spend: number; findings: number; cases: number; at_risk: number; open_cases: number; high_severity_cases: number }
  at_risk_by_department: AtRisk[]
  at_risk_by_detector: AtRisk[]
  monthly: { month: string; spend: number; flagged: number }[]
}
export type Transaction = Record<string, unknown>
export type Hit = { detector: string; detector_name: string; score: number; severity: string; exposure: string; details: Record<string, unknown> }
export type Finding = {
  txn_id: string
  risk_score: number
  exposure: string
  detectors: string[]
  transaction: Transaction | null
  hits: Hit[]
  matched: Transaction[]
}
export type CaseDetail = {
  id: number
  dataset_id: number
  pattern: string
  entity: string
  severity: string
  department: string | null
  risk_score: number
  exposure: string
  status: string
  explanation: {
    title: string
    explanation: string
    why_flagged: string[]
    possible_innocent_reasons: string[]
    suggested_next_step: string
    confidence: string
  } | null
  feedback: Review[]
  findings: Finding[]
}
export type Decision = 'confirm' | 'dismiss' | 'needs_info'
export type Review = { decision: Decision; comment: string | null; by: string | null; at: string }

const DETECTORS: Record<string, string> = {
  isolation_forest: 'Unusual mix of features (ML)',
  peer_z: 'Far above its peers',
  frequency: 'Burst of activity',
  round_amount: 'Unusual round amount',
  benford: "Digits break Benford's law",
  dept_drift: 'Department spending jump',
}

/** "R5" -> "Split purchase". Falls back to the raw name while the rules load. */
export const detectorLabel = (name: string, rules: Rules) => DETECTORS[name] ?? rules.get(name)?.title ?? name

export const caseTitle = (c: { title?: string | null; pattern: string; entity: string }, rules: Rules) =>
  c.title || `${detectorLabel(c.pattern, rules)}: ${c.entity}`

/** One plain-English sentence for what a detector saw. */
export function describeHit(hit: Hit, rules: Rules): string {
  const d = hit.details
  const n = (key: string) => Number(d[key]).toLocaleString(undefined, { maximumFractionDigits: 2 })
  switch (hit.detector_name) {
    case 'isolation_forest':
      return (d.reasons as string[]).join('; ')
    case 'peer_z':
      return `${n('times_typical')}x the typical amount for similar transactions (${money(Number(d.peer_median), 2)})`
    case 'frequency':
      return `${n('day_count')} transactions in one day, where ${n('usual')} is usual`
    case 'round_amount':
      return `A round amount, where only ${(Number(d.round_share) * 100).toFixed(1)}% of ${n('history')} past amounts are round`
    case 'benford':
      return `First digits of these amounts are ${n('benford_mad')} away from the expected pattern; ${n('chance_mad')} would be normal by chance`
    default:
      return rules.get(hit.detector_name)?.description ?? 'Matched this rule'
  }
}

// The rule details worth reading; the rest repeats the transaction itself.
const FACTS: Record<string, string> = {
  parts: 'Invoices that day',
  day_total: 'Day total',
  below_limit_by: 'Below the limit by',
  vendor_age_days: 'Vendor age in days',
  p95_payment: '95% of payments are under',
  matched_on: 'Matched on',
  employee_name: 'Employee',
  reason: 'Reason',
  posting_time: 'Posted at',
  merchant_category: 'Merchant category',
  expected_categories: 'Account expects',
  day_km: 'Kilometres that day',
  days_late: 'Days late',
}

const MONEY_FACTS = ['day_total', 'below_limit_by', 'p95_payment']

export function hitFacts(hit: Hit): { label: string; value: string }[] {
  if (hit.detector !== 'rule') return []
  return Object.entries(FACTS)
    .filter(([key]) => hit.details[key] != null)
    .map(([key, label]) => {
      const value = hit.details[key]
      const isNumber = typeof value !== 'object' && value !== '' && Number.isFinite(Number(value))
      const text = isNumber
        ? MONEY_FACTS.includes(key)
          ? money(Number(value), 2)
          : Number(value).toLocaleString(undefined, { maximumFractionDigits: 2 })
        : String(value)
      return { label, value: Array.isArray(value) ? value.join(', ') : text }
    })
}

/** "Lumen Supply Partners" for VEN-0071, when one of the case's transactions names it. */
export function entityName(c: CaseDetail): string | null {
  for (const { transaction: t } of c.findings) {
    if (t?.vendor_id === c.entity && t.vendor_name) return String(t.vendor_name)
    if (t?.employee_id === c.entity && t.employee_name) return String(t.employee_name)
  }
  return null
}

/** What pushed the ML score up, strongest first. Negative SHAP values mean "more unusual", so the sign is
 * flipped; the backend writes its reasons in this same order. */
export function shapBars(hit: Hit) {
  const reasons = hit.details.reasons as string[]
  return Object.entries(hit.details.top_features as Record<string, number>)
    .sort(([, a], [, b]) => a - b)
    .map(([feature, value], i) => ({ name: feature, label: reasons[i] ?? feature, value: -value }))
}

/** Each detector once, with its strongest hit. */
export function strongestHits(findings: Finding[]): Hit[] {
  const best = new Map<string, Hit>()
  for (const hit of findings.flatMap((f) => f.hits)) {
    const seen = best.get(hit.detector_name)
    if (!seen || hit.score > seen.score) best.set(hit.detector_name, hit)
  }
  return [...best.values()].sort((a, b) => b.score - a.score)
}

export const transactionId = (t: Transaction) => String(t.txn_id ?? t.claim_id)

// GL lines and expense claims name the same thing differently.
export const TXN_FIELDS: { label: string; keys: string[]; money?: boolean }[] = [
  { label: 'ID', keys: ['txn_id', 'claim_id'] },
  { label: 'Date', keys: ['posting_date', 'expense_date'] },
  { label: 'Time', keys: ['posting_time'] },
  { label: 'Submitted', keys: ['submit_date'] },
  { label: 'Vendor', keys: ['vendor_name', 'vendor_id'] },
  { label: 'Employee', keys: ['employee_name', 'employee_id'] },
  { label: 'Merchant', keys: ['merchant_clean', 'merchant_raw'] },
  { label: 'City', keys: ['city'] },
  { label: 'Invoice', keys: ['invoice_number'] },
  { label: 'Amount', keys: ['amount'], money: true },
  { label: 'Account', keys: ['gl_account_name', 'gl_account'] },
  { label: 'Department', keys: ['department'] },
  { label: 'Description', keys: ['description'] },
  { label: 'Created by', keys: ['created_by'] },
  { label: 'Approved by', keys: ['approved_by', 'approver_id'] },
]

export function fieldValue(t: Transaction, field: { keys: string[] }): string | null {
  for (const key of field.keys) if (t[key] != null && t[key] !== '') return String(t[key])
  return null
}
