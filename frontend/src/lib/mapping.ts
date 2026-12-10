// The endpoint returns a plain dict, so its shape is written out here.
export type Suggestion = {
  files: Record<
    string,
    {
      file: string
      columns: { source: string; target: string | null; confidence: number }[]
      targets: string[]
      missing_required: string[]
    }
  >
}
export type Mapping = Record<string, Record<string, string>> // kind -> source -> target ('' = skip)

export function withEdits(suggestion: Suggestion, edits: Mapping): Mapping {
  return Object.fromEntries(
    Object.entries(suggestion.files).map(([kind, f]) => [
      kind,
      Object.fromEntries(f.columns.map((c) => [c.source, edits[kind]?.[c.source] ?? c.target ?? ''])),
    ]),
  )
}

/** Drops the skipped columns: the API wants only source -> canonical pairs. */
export function toPayload(mapping: Mapping): Mapping {
  return Object.fromEntries(
    Object.entries(mapping).map(([kind, columns]) => [kind, Object.fromEntries(Object.entries(columns).filter(([, target]) => target))]),
  )
}
