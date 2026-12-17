import { expect, it } from 'vitest'
import { fileNameFrom } from './download'

it('reads the file name the API sends, quoted, encoded or missing', () => {
  expect(fileNameFrom('attachment; filename="ledgeriq-demo-2026-12-17.pdf"')).toBe('ledgeriq-demo-2026-12-17.pdf')
  expect(fileNameFrom("attachment; filename*=UTF-8''ledgeriq%20demo.xlsx")).toBe('ledgeriq demo.xlsx')
  expect(fileNameFrom('attachment')).toBeNull()
  expect(fileNameFrom(null)).toBeNull()
})
