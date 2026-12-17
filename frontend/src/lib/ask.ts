// POST /api/ask returns a plain dict, so its shape is written out here.
export type RuleDraft = { name: string; title: string; description: string; severity: 'low' | 'medium' | 'high'; requires: string[]; exposure_expr: string }
export type AskResult = {
  question: string
  sql: string
  error: string | null
  attempts: number
  rule?: RuleDraft
  columns?: string[]
  rows?: unknown[][]
  truncated?: boolean
}

/** A cell as text: numbers keep their decimals, nothing shows as a dash. */
export const cell = (value: unknown) => (value === null || value === undefined || value === '' ? '–' : typeof value === 'object' ? JSON.stringify(value) : String(value))
