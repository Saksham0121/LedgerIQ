import { expect, it } from 'vitest'
import { type Suggestion, toPayload, withEdits } from './mapping'

const suggestion: Suggestion = {
  files: {
    gl_lines: {
      file: 'gl.csv',
      columns: [
        { source: 'Doc No', target: 'txn_id', confidence: 0.9 },
        { source: 'Amt', target: 'amount', confidence: 0.7 },
        { source: 'Notes', target: null, confidence: 0 },
      ],
      targets: ['txn_id', 'amount', 'memo'],
      missing_required: [],
    },
  },
}

it('applies edits on top of the suggestion and drops skipped columns', () => {
  const mapping = withEdits(suggestion, { gl_lines: { Notes: 'memo', Amt: '' } })
  expect(mapping).toEqual({ gl_lines: { 'Doc No': 'txn_id', Amt: '', Notes: 'memo' } })
  expect(toPayload(mapping)).toEqual({ gl_lines: { 'Doc No': 'txn_id', Notes: 'memo' } })
})
