import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import type { Overview } from '@/lib/cases'
import { money, moneyShort } from '@/lib/format'

const SERIES = [
  { key: 'spend', name: 'Total spend', color: 'var(--chart-1)' },
  { key: 'flagged', name: 'Flagged', color: 'var(--chart-2)' },
] as const

const monthName = (month: string) =>
  new Date(`${month}-01T00:00:00`).toLocaleDateString(undefined, { month: 'short', year: '2-digit' })

export function MonthlyChart({ data }: { data: Overview['monthly'] }) {
  const axis = { stroke: 'var(--border)', tick: { fill: 'var(--muted-foreground)', fontSize: 12 }, tickLine: false }
  return (
    <>
      <ResponsiveContainer width="100%" height={260}>
        <LineChart data={data} margin={{ top: 8, right: 16, bottom: 0, left: 0 }}>
          <CartesianGrid vertical={false} stroke="var(--border)" />
          <XAxis dataKey="month" tickFormatter={monthName} minTickGap={16} {...axis} />
          <YAxis niceTicks="snap125" tickFormatter={moneyShort} width={64} {...axis} axisLine={false} />
          <Tooltip
            formatter={(value) => money(Number(value))}
            labelFormatter={(month) => monthName(String(month))}
            contentStyle={{ background: 'var(--popover)', border: '1px solid var(--border)', borderRadius: 8 }}
            itemStyle={{ color: 'var(--popover-foreground)' }}
            cursor={{ stroke: 'var(--muted-foreground)' }}
          />
          <Legend itemSorter={null} iconType="plainline" formatter={(name) => <span className="text-sm text-foreground">{name}</span>} />
          {SERIES.map((s) => (
            <Line
              key={s.key}
              dataKey={s.key}
              name={s.name}
              stroke={s.color}
              strokeWidth={2}
              dot={false}
              activeDot={{ r: 4, stroke: 'var(--card)', strokeWidth: 2 }}
              isAnimationActive={false}
            />
          ))}
        </LineChart>
      </ResponsiveContainer>
      <details className="mt-2 text-sm">
        <summary className="cursor-pointer py-1 text-muted-foreground">Show as a table</summary>
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Month</TableHead>
              <TableHead className="text-right">Total spend</TableHead>
              <TableHead className="text-right">Flagged</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {data.map((row) => (
              <TableRow key={row.month}>
                <TableCell>{monthName(row.month)}</TableCell>
                <TableCell className="text-right tabular-nums">{money(row.spend)}</TableCell>
                <TableCell className="text-right tabular-nums">{money(row.flagged)}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </details>
    </>
  )
}
