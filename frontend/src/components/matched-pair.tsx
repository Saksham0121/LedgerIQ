import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { fieldValue, type Transaction, transactionId, TXN_FIELDS } from '@/lib/cases'
import { money } from '@/lib/format'

/** The flagged transaction next to the one(s) it was matched with, e.g. both halves of a duplicate. */
export function MatchedPair({ flagged, matched }: { flagged: Transaction; matched: Transaction[] }) {
  // two rules can point at the same original
  const others = [...new Map(matched.map((m) => [transactionId(m), m])).values()]
  const sides = [flagged, ...others]
  const rows = TXN_FIELDS.map((field) => ({ ...field, values: sides.map((s) => fieldValue(s, field)) })).filter((r) => r.values.some((v) => v !== null))
  return (
    <Card>
      <CardHeader>
        <CardTitle>Compared side by side</CardTitle>
        <CardDescription>The flagged transaction and the one it was matched with.</CardDescription>
      </CardHeader>
      <CardContent>
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead className="w-32">
                <span className="sr-only">Field</span>
              </TableHead>
              <TableHead>Flagged</TableHead>
              {others.map((m) => (
                <TableHead key={transactionId(m)}>Matched with</TableHead>
              ))}
              <TableHead className="w-24">
                <span className="sr-only">Comparison</span>
              </TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.map((row) => {
              const same = row.values.every((v) => v === row.values[0])
              return (
                <TableRow key={row.label}>
                  <TableCell className="text-muted-foreground">{row.label}</TableCell>
                  {row.values.map((value, i) => (
                    <TableCell key={transactionId(sides[i])} className={`whitespace-normal ${same ? '' : 'font-medium'}`}>
                      {value === null ? '–' : row.money ? money(Number(value), 2) : value}
                    </TableCell>
                  ))}
                  <TableCell className="text-xs text-muted-foreground">{same ? 'same' : 'different'}</TableCell>
                </TableRow>
              )
            })}
          </TableBody>
        </Table>
      </CardContent>
    </Card>
  )
}
