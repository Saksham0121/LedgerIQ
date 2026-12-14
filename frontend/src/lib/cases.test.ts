import { expect, it } from 'vitest'
import { type CaseDetail, entityName, fieldValue, type Finding, type Hit, hitFacts, shapBars, strongestHits, TXN_FIELDS, transactionId } from './cases'

const hit = (detector_name: string, score: number, details = {}): Hit => ({ detector: 'ml', detector_name, score, severity: 'medium', exposure: '1', details })

it('pairs each SHAP value with its reason whatever order the JSON keys arrive in', () => {
  const ml = hit('isolation_forest', 1, {
    reasons: ['amount 12.1x typical', 'unusual department', 'far from peers'],
    top_features: { peer_z: -0.79, freq_department: -0.88, ratio_to_entity_median: -1.7 },
  })
  expect(shapBars(ml).map((b) => [b.label, b.value])).toEqual([
    ['amount 12.1x typical', 1.7],
    ['unusual department', 0.88],
    ['far from peers', 0.79],
  ])
})

it('keeps the strongest hit of each detector', () => {
  const finding = (hits: Hit[]) => ({ hits }) as Finding
  const best = strongestHits([finding([hit('R5', 0.5), hit('peer_z', 0.8)]), finding([hit('R5', 1)])])
  expect(best.map((h) => [h.detector_name, h.score])).toEqual([['R5', 1], ['peer_z', 0.8]])
})

it('reads both GL lines and expense claims', () => {
  const date = TXN_FIELDS.find((f) => f.label === 'Date')!
  expect(fieldValue({ posting_date: '2025-01-02' }, date)).toBe('2025-01-02')
  expect(fieldValue({ expense_date: '2025-03-04' }, date)).toBe('2025-03-04')
  expect(transactionId({ claim_id: 'EX-1' })).toBe('EX-1')
})

it('shows the rule facts that the transaction itself does not', () => {
  const rule = { ...hit('R5', 1, { parts: 3, day_total: '9488.84', vendor_id: 'VEN-1', amount: '4071.22', matched_on: null }), detector: 'rule' }
  expect(hitFacts(rule).map((f) => f.label)).toEqual(['Invoices that day', 'Day total'])
})

it('names the vendor or employee behind the ID', () => {
  const of = (transaction: object | null) => entityName({ entity: 'VEN-1', findings: [{ transaction }] } as CaseDetail)
  expect(of({ vendor_id: 'VEN-1', vendor_name: 'Lumen' })).toBe('Lumen')
  expect(of({ vendor_id: 'VEN-2', vendor_name: 'Other' })).toBeNull()
  expect(of(null)).toBeNull()
})
