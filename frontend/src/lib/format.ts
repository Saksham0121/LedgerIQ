export const number = (n: number) => n.toLocaleString()
export const percent = (n: number) => `${Math.round(n * 100)}%`
export const money = (n: number, cents: 0 | 2 = 0) =>
  n.toLocaleString(undefined, { style: 'currency', currency: 'USD', currencyDisplay: 'narrowSymbol', minimumFractionDigits: cents, maximumFractionDigits: cents })
/** $1.7M, for headline numbers and chart axes. */
export const moneyShort = (n: number) =>
  n.toLocaleString(undefined, { style: 'currency', currency: 'USD', currencyDisplay: 'narrowSymbol', notation: 'compact', maximumFractionDigits: 1 })
export const date = (iso: string) => new Date(iso).toLocaleDateString()

export const KIND_LABELS: Record<string, string> = {
  gl_lines: 'General ledger lines',
  expenses: 'Expense claims',
  vendors: 'Vendor master',
  employees: 'Employee master',
  coa: 'Chart of accounts',
}
export const kindLabel = (kind: string) => KIND_LABELS[kind] ?? kind
