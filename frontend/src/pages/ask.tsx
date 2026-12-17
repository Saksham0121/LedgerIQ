import { useMutation, useQuery } from '@tanstack/react-query'
import { type FormEvent, useState } from 'react'
import { Link } from 'react-router'
import { api, unwrap } from '@/api/client'
import { Empty, ErrorState, Loading, PageHeader } from '@/components/states'
import { Button, buttonVariants } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { type AskResult, cell, type RuleDraft } from '@/lib/ask'
import { useSelectedDataset } from '@/lib/dataset'
import { number } from '@/lib/format'
import { useRole } from '@/lib/session'

const SELECT = 'h-8 rounded-lg border border-input bg-background px-2 text-sm outline-none focus-visible:ring-3 focus-visible:ring-ring/50'

function SaveAsRule({ datasetId, draft, sql }: { datasetId: number; draft: RuleDraft; sql: string }) {
  const [rule, setRule] = useState(draft)
  const save = useMutation({ mutationFn: () => unwrap(api.POST('/api/rules/custom', { body: { dataset_id: datasetId, ...rule, sql } })) })
  const submit = (event: FormEvent) => {
    event.preventDefault()
    save.mutate()
  }
  if (save.data)
    return (
      <p role="status" className="text-sm">
        Saved as <span className="font-medium">{save.data.title}</span>. It runs with every analysis from now on.{' '}
        <Link to="/rules" className="underline underline-offset-4">
          See it on the Rules page
        </Link>
      </p>
    )
  return (
    <form onSubmit={submit} className="grid gap-3">
      <div className="grid gap-3 sm:grid-cols-[12rem_1fr_8rem]">
        <div className="grid gap-1.5">
          <Label htmlFor="rule-name">Short name</Label>
          <Input id="rule-name" required pattern="[A-Za-z][A-Za-z0-9_]{2,39}" title="3-40 letters, digits or _, starting with a letter" value={rule.name} onChange={(e) => setRule({ ...rule, name: e.target.value })} />
        </div>
        <div className="grid gap-1.5">
          <Label htmlFor="rule-title">Title</Label>
          <Input id="rule-title" required minLength={3} maxLength={200} value={rule.title} onChange={(e) => setRule({ ...rule, title: e.target.value })} />
        </div>
        <div className="grid gap-1.5">
          <Label htmlFor="rule-severity">Severity</Label>
          <select id="rule-severity" className={SELECT} value={rule.severity} onChange={(e) => setRule({ ...rule, severity: e.target.value as RuleDraft['severity'] })}>
            <option value="low">Low</option>
            <option value="medium">Medium</option>
            <option value="high">High</option>
          </select>
        </div>
      </div>
      {save.error && <ErrorState error={save.error} />}
      <div>
        <Button type="submit" variant="outline" disabled={save.isPending}>
          {save.isPending ? 'Checking and saving…' : 'Save as rule'}
        </Button>
      </div>
    </form>
  )
}

function Answer({ result, datasetId }: { result: AskResult; datasetId: number }) {
  const { canReview } = useRole()
  const rows = result.rows ?? []
  return (
    <div className="grid gap-4">
      <Card>
        <CardHeader>
          <CardTitle>The query that ran</CardTitle>
          <CardDescription>
            Checked to be read-only and run on this dataset alone{result.attempts > 1 ? ', after one correction' : ''}.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <pre className="overflow-x-auto rounded-lg bg-muted p-3 text-xs leading-relaxed">
            <code>{result.sql}</code>
          </pre>
        </CardContent>
      </Card>
      {result.error ? (
        <ErrorState error={new Error(`The query could not run: ${result.error}. Try rewording the question.`)} />
      ) : (
        <Card>
          <CardHeader>
            <CardTitle>
              {number(rows.length)} {rows.length === 1 ? 'row' : 'rows'}
            </CardTitle>
            {rows.length === 0 && <CardDescription>Nothing in this dataset matches.</CardDescription>}
            {result.truncated && <CardDescription>Only the first {number(rows.length)} are shown.</CardDescription>}
          </CardHeader>
          <CardContent className="grid gap-6">
            {rows.length > 0 && (
              <Table>
                <TableHeader>
                  <TableRow>
                    {result.columns!.map((c) => (
                      <TableHead key={c}>{c}</TableHead>
                    ))}
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {rows.map((row, i) => (
                    <TableRow key={i}>
                      {row.map((value, j) => (
                        <TableCell key={j} className={typeof value === 'number' ? 'text-right tabular-nums' : undefined}>
                          {cell(value)}
                        </TableCell>
                      ))}
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            )}
            {canReview && result.rule && (
              <div className="grid gap-3 border-t pt-4">
                <div>
                  <h3 className="font-medium">Keep it as a rule</h3>
                  <p className="text-sm text-muted-foreground">Every analysis will then flag the rows this query finds.</p>
                </div>
                <SaveAsRule key={result.sql} datasetId={datasetId} draft={result.rule} sql={result.sql} />
              </div>
            )}
          </CardContent>
        </Card>
      )}
    </div>
  )
}

export function AskPage() {
  const [datasetId] = useSelectedDataset()
  const [question, setQuestion] = useState('')
  const suggestions = useQuery({
    queryKey: ['suggestions', datasetId],
    enabled: datasetId !== null,
    staleTime: Infinity,
    queryFn: () => unwrap(api.GET('/api/ask/suggestions', { params: { query: { dataset_id: datasetId! } } })) as Promise<{ title: string; question: string }[]>,
  })
  const ask = useMutation({
    mutationFn: (q: string) => unwrap(api.POST('/api/ask', { body: { dataset_id: datasetId!, question: q } })) as Promise<AskResult>,
  })
  const run = (q: string) => {
    setQuestion(q)
    if (q.trim().length >= 3) ask.mutate(q.trim())
  }
  const submit = (event: FormEvent) => {
    event.preventDefault()
    run(question)
  }

  const header = <PageHeader title="Ask the ledger" description="Ask in plain English. You see the exact query that ran, and can keep it as a rule." />
  if (datasetId === null)
    return (
      <>
        {header}
        <Empty title="No data yet">
          <Link className={buttonVariants({ variant: 'outline' })} to="/datasets">Go to datasets</Link>
        </Empty>
      </>
    )

  return (
    <>
      {header}
      <div className="grid gap-4">
        <form onSubmit={submit} className="flex flex-wrap gap-2">
          <Label htmlFor="question" className="sr-only">
            Your question
          </Label>
          <Input
            id="question"
            value={question}
            minLength={3}
            maxLength={500}
            required
            placeholder="e.g. Which employees claimed two hotels on the same night?"
            onChange={(e) => setQuestion(e.target.value)}
            className="min-w-64 flex-1"
          />
          <Button type="submit" disabled={ask.isPending}>
            {ask.isPending ? 'Asking…' : 'Ask'}
          </Button>
        </form>
        {suggestions.data && suggestions.data.length > 0 && (
          <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Suggested questions">
            <span className="text-sm text-muted-foreground">Try:</span>
            {suggestions.data.map((s) => (
              <Button key={s.question} variant="outline" size="sm" title={s.question} disabled={ask.isPending} onClick={() => run(s.question)}>
                {s.title}
              </Button>
            ))}
          </div>
        )}
        {ask.isPending ? (
          <Loading label="Writing and checking the query. This can take up to a minute…" />
        ) : ask.error ? (
          <ErrorState error={ask.error} />
        ) : (
          ask.data && <Answer result={ask.data} datasetId={datasetId} />
        )}
      </div>
    </>
  )
}
