export const number = (n: number) => n.toLocaleString()
export const percent = (n: number) => `${Math.round(n * 100)}%`
export const money = (n: number) =>
  n.toLocaleString(undefined, { style: 'currency', currency: 'USD', maximumFractionDigits: 0 })
export const date = (iso: string) => new Date(iso).toLocaleDateString()

export const KIND_LABELS: Record<string, string> = {
  gl_lines: 'General ledger lines',
  expenses: 'Expense claims',
  vendors: 'Vendor master',
  employees: 'Employee master',
  coa: 'Chart of accounts',
}
export const kindLabel = (kind: string) => KIND_LABELS[kind] ?? kind
