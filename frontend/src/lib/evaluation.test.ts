import { expect, it } from 'vitest'
import { ranked, type Scores } from './evaluation'

const s = (recall: number, precision: number, flagged = 10) => ({ recall, precision, flagged }) as Scores

it('ranks detectors by how much they found, then by precision, and drops silent ones', () => {
  const order = ranked({ benford: s(0.4, 0.2), R1: s(0.02, 1), R8: s(0.04, 1), R2: s(0.02, 0.5), R9: s(0, 0, 0) }).map(([name]) => name)
  expect(order).toEqual(['benford', 'R8', 'R1', 'R2'])
})
