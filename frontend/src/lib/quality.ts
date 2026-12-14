// The ingest report is a plain dict per file; these are the keys the backend writes (services/ingest/clean.py).
export type FileReport = {
  file: string
  rows_read?: number
  rows_written?: number
  rows_dropped?: number
  blank_rows_removed?: number
  exact_duplicate_rows?: number
  repeated_ids?: number
  ids_also_in_ledger?: number
  negative_amounts?: number
  converted_rows?: number
  currency_filled_with_base?: number
  unknown_currency?: string[]
  unparseable?: Record<string, { count: number; examples: string[] }>
  rows_dropped_missing_required?: Record<string, number>
  nulls?: Record<string, number>
  columns_not_provided?: string[]
  unmapped_source_columns?: string[]
}
export type QualityReport = {
  dataset_id: number
  status: string
  files: Record<string, FileReport>
  unmapped_gl_accounts: Record<string, string[]> | null
}
export type Issue = { file: string; severity: 'high' | 'medium' | 'info'; issue: string; detail: string }

const counts = (values?: Record<string, number>) =>
  Object.entries(values ?? {})
    .filter(([, n]) => n > 0)
    .map(([column, n]) => `${column}: ${n.toLocaleString()}`)
    .join(', ')

const unreadable = (values: FileReport['unparseable'] = {}) =>
  Object.entries(values)
    .filter(([, v]) => v.count > 0)
    .map(([column, v]) => `${column}: ${v.count.toLocaleString()} (e.g. ${v.examples.map((e) => `"${e}"`).join(', ')})`)
    .join('; ')

/** Flattens the report into one row per problem, worst first. Zero counts are not problems. */
export function qualityIssues(report: QualityReport): Issue[] {
  const issues: Issue[] = []
  for (const [kind, r] of Object.entries(report.files)) {
    const add = (severity: Issue['severity'], issue: string, detail: string | number | undefined) => {
      if (detail) issues.push({ file: kind, severity, issue, detail: typeof detail === 'number' ? detail.toLocaleString() : detail })
    }
    add('high', 'Rows dropped: required value missing', counts(r.rows_dropped_missing_required))
    add('high', 'Values that could not be read', unreadable(r.unparseable))
    add('high', 'Unknown currency codes', r.unknown_currency?.join(', '))
    add('medium', 'Exact duplicate rows', r.exact_duplicate_rows)
    add('medium', 'Repeated IDs', r.repeated_ids)
    // a column the file never had is empty too, but it has its own line below
    const given = Object.entries(r.nulls ?? {}).filter(([column]) => !r.columns_not_provided?.includes(column))
    add('medium', 'Empty values', counts(Object.fromEntries(given)))
    add('info', 'Claim IDs also used in the ledger, now prefixed with EXP:', r.ids_also_in_ledger)
    add('info', 'Negative amounts (credits)', r.negative_amounts)
    add('info', 'Blank rows removed', r.blank_rows_removed)
    add('info', 'Currency missing, base currency assumed', r.currency_filled_with_base)
    add('info', 'Rows converted from another currency', r.converted_rows)
    add('info', 'Columns not in the file', r.columns_not_provided?.join(', '))
    add('info', 'Columns in the file that were skipped', r.unmapped_source_columns?.join(', '))
  }
  for (const [kind, accounts] of Object.entries(report.unmapped_gl_accounts ?? {})) {
    if (accounts.length) issues.push({ file: kind, severity: 'high', issue: 'GL accounts missing from the chart of accounts', detail: accounts.join(', ') })
  }
  const order = { high: 0, medium: 1, info: 2 }
  return issues.sort((a, b) => order[a.severity] - order[b.severity])
}
