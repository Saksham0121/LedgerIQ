import { describe, expect, it } from 'vitest'
import { qualityIssues, type QualityReport } from './quality'

const report = (files: QualityReport['files'], unmapped: QualityReport['unmapped_gl_accounts'] = null): QualityReport => ({
  dataset_id: 1,
  status: 'ready',
  files,
  unmapped_gl_accounts: unmapped,
})

describe('qualityIssues', () => {
  it('reports nothing for a clean file', () => {
    expect(qualityIssues(report({ gl_lines: { file: 'gl.csv', rows_read: 10, rows_written: 10, exact_duplicate_rows: 0, nulls: {} } }))).toEqual([])
  })

  it('lists problems worst first and skips zero counts', () => {
    const issues = qualityIssues(
      report(
        {
          expenses: {
            file: 'x.csv',
            blank_rows_removed: 2,
            exact_duplicate_rows: 3,
            nulls: { city: 5, mileage_km: 20 },
            columns_not_provided: ['mileage_km'],
            unparseable: { amount: { count: 4, examples: ['1.234,56', 'n/a'] } },
          },
        },
        { expenses: ['9999'], gl_lines: [] },
      ),
    )
    expect(issues.map((i) => [i.severity, i.issue, i.detail])).toEqual([
      ['high', 'Values that could not be read', 'amount: 4 (e.g. "1.234,56", "n/a")'],
      ['high', 'GL accounts missing from the chart of accounts', '9999'],
      ['medium', 'Exact duplicate rows', '3'],
      ['medium', 'Empty values', 'city: 5'],
      ['info', 'Blank rows removed', '2'],
      ['info', 'Columns not in the file', 'mileage_km'],
    ])
  })
})
