import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { api, unwrap } from '@/api/client'
import { ErrorState } from '@/components/states'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Label } from '@/components/ui/label'
import { type CaseDetail, type Decision, detectorLabel, type Rules } from '@/lib/cases'
import { date } from '@/lib/format'
import { useRole } from '@/lib/session'

const DECISIONS: { decision: Decision; label: string }[] = [
  { decision: 'confirm', label: 'Confirm' },
  { decision: 'dismiss', label: 'Dismiss' },
  { decision: 'needs_info', label: 'Needs info' },
]
const DONE: Record<Decision, string> = { confirm: 'Confirmed', dismiss: 'Dismissed', needs_info: 'Needs info' }
const STATUS: Record<Decision, string> = { confirm: 'confirmed', dismiss: 'dismissed', needs_info: 'needs_info' }

/** Decide on a case, and stop flagging its vendor or employee for this pattern. Viewers see the history only. */
export function CaseReview({ c, rules }: { c: CaseDetail; rules: Rules }) {
  const { canReview } = useRole()
  const queryClient = useQueryClient()
  const [comment, setComment] = useState('')
  // the status shows on the list and the overview too
  const refresh = () => queryClient.invalidateQueries({ predicate: (q) => ['case', 'cases', 'overview'].includes(String(q.queryKey[0])) })

  const decide = useMutation({
    mutationFn: (decision: Decision) =>
      unwrap(api.POST('/api/cases/{case_id}/feedback', { params: { path: { case_id: c.id } }, body: { decision, comment: comment.trim() || null } })),
    onSuccess: () => {
      setComment('')
      refresh()
    },
  })
  const pair = { entity: c.entity, pattern: c.pattern }
  const suppress = useMutation({ mutationFn: () => unwrap(api.POST('/api/suppressions', { body: pair })) })
  const undo = useMutation({
    mutationFn: (id: number) => unwrap(api.DELETE('/api/suppressions/{suppression_id}', { params: { path: { suppression_id: id } } })),
    onSuccess: () => suppress.reset(),
  })
  const pattern = detectorLabel(c.pattern, rules)

  return (
    <Card>
      <CardHeader>
        <CardTitle>Review</CardTitle>
        <CardDescription>
          {c.feedback.length ? 'Your decisions teach LedgerIQ how much to trust each check.' : 'No decision yet.'}
        </CardDescription>
      </CardHeader>
      <CardContent className="grid gap-4">
        {canReview && (
          <div className="grid gap-2">
            <Label htmlFor="review-comment">Comment (optional)</Label>
            <textarea
              id="review-comment"
              value={comment}
              maxLength={2000}
              rows={2}
              onChange={(e) => setComment(e.target.value)}
              placeholder="e.g. Vendor confirmed it billed twice"
              className="w-full rounded-lg border border-input bg-transparent px-2.5 py-1.5 text-sm outline-none placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 dark:bg-input/30"
            />
            <div className="flex flex-wrap gap-2">
              {DECISIONS.map(({ decision, label }) => (
                <Button
                  key={decision}
                  variant={decision === 'confirm' ? 'default' : 'outline'}
                  disabled={decide.isPending}
                  aria-pressed={c.status === STATUS[decision]}
                  onClick={() => decide.mutate(decision)}
                >
                  {label}
                </Button>
              ))}
            </div>
            {decide.error && <ErrorState error={decide.error} />}
          </div>
        )}
        {c.feedback.length > 0 && (
          <ol className="grid gap-2 text-sm">
            {c.feedback.map((r) => (
              <li key={r.at} className="border-l-2 pl-3">
                <span className="font-medium">{DONE[r.decision]}</span>
                <span className="text-muted-foreground">
                  {' '}
                  · {r.by ?? 'a former user'} · {date(r.at)}
                </span>
                {r.comment && <p className="mt-0.5 whitespace-pre-wrap">{r.comment}</p>}
              </li>
            ))}
          </ol>
        )}
        {canReview && (
          <div className="border-t pt-3 text-sm">
            {suppress.data ? (
              <p role="status" className="flex flex-wrap items-center gap-2">
                From the next analysis on, {c.entity} won't be flagged for “{pattern}”.
                <Button variant="outline" size="sm" disabled={undo.isPending} onClick={() => undo.mutate(suppress.data.id)}>
                  Undo
                </Button>
              </p>
            ) : (
              <Button variant="ghost" size="sm" className="-ml-2.5" disabled={suppress.isPending} onClick={() => suppress.mutate()}>
                Don't flag {c.entity} for “{pattern}” again
              </Button>
            )}
            {(suppress.error || undo.error) && <ErrorState error={(suppress.error ?? undo.error)!} />}
          </div>
        )}
      </CardContent>
    </Card>
  )
}
