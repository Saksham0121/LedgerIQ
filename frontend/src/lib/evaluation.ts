// GET /api/eval/{id} returns the metrics dict written by services/evaluate.py.
export type Scores = {
  flagged: number
  precision: number
  recall: number
  review_budget: number
  'recall@budget': number
} & Record<`precision@${number}` | `dollars@${number}`, number>
export type Metrics = {
  planted: number
  combined: { union: Scores; weighted: Scores }
  detectors: Record<string, Scores>
  weighted_beats_union?: boolean
}
export const KS = [50, 100, 200] as const

/** Detectors that flagged something, the one that found most of the planted anomalies first. */
export const ranked = (detectors: Metrics['detectors']) =>
  Object.entries(detectors)
    .filter(([, s]) => s.flagged > 0)
    .sort(([an, a], [bn, b]) => b.recall - a.recall || b.precision - a.precision || an.localeCompare(bn))
