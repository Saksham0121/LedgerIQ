import { useMutation, useQueryClient } from '@tanstack/react-query'
import { FileUp } from 'lucide-react'
import { type DragEvent, type FormEvent, useRef, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router'
import { api, unwrap } from '@/api/client'
import type { operations } from '@/api/schema'
import { ErrorState, PageHeader } from '@/components/states'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { selectDataset, useDatasets } from '@/lib/dataset'
import { KIND_LABELS, kindLabel } from '@/lib/format'

type Kind = NonNullable<operations['upload_api_datasets_upload_post']['requestBody']['content']['multipart/form-data']['kind']>

const KINDS = Object.keys(KIND_LABELS) as Kind[]
const ACCEPT = '.csv,.xlsx'

export function UploadPage() {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  // ?dataset=12 adds the file to that dataset, so rules that compare files can run
  const target = Number(useSearchParams()[0].get('dataset')) || null
  const existing = useDatasets().data?.items.find((d) => d.id === target)
  const input = useRef<HTMLInputElement>(null)
  const [file, setFile] = useState<File | null>(null)
  const [kind, setKind] = useState<Kind>('gl_lines')
  const [name, setName] = useState('')
  const [dragging, setDragging] = useState(false)

  const upload = useMutation({
    mutationFn: (form: FormData) =>
      unwrap(
        api.POST('/api/datasets/upload', {
          // the generated type describes the form fields; the browser sends the FormData as-is
          body: form as never,
          bodySerializer: (body) => body as unknown as FormData,
        }),
      ),
    onSuccess: (dataset) => {
      queryClient.removeQueries({ queryKey: ['mapping-suggestion', dataset.id] })
      selectDataset(dataset.id)
      queryClient.invalidateQueries({ queryKey: ['datasets'] })
      navigate(`/datasets/${dataset.id}/mapping`)
    },
  })

  const pick = (picked: File | undefined) => {
    if (picked) setFile(picked)
  }
  const drop = (event: DragEvent) => {
    event.preventDefault()
    setDragging(false)
    pick(event.dataTransfer.files[0])
  }
  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (!file) return
    const form = new FormData()
    form.append('file', file)
    form.append('kind', kind)
    if (target) form.append('dataset_id', String(target))
    else if (name.trim()) form.append('name', name.trim())
    upload.mutate(form)
  }

  return (
    <>
      <PageHeader
        title={target ? `Add a file to ${existing?.name ?? 'the dataset'}` : 'Upload a file'}
        description="CSV or Excel. You will check how its columns map before anything is loaded."
      />
      <Card className="max-w-2xl">
        <CardContent>
          <form onSubmit={submit} className="grid gap-5">
            <button
              type="button"
              onClick={() => input.current?.click()}
              onDragOver={(e) => {
                e.preventDefault()
                setDragging(true)
              }}
              onDragLeave={() => setDragging(false)}
              onDrop={drop}
              className={`flex flex-col items-center gap-2 rounded-lg border-2 border-dashed p-10 text-sm transition-colors ${
                dragging ? 'border-primary bg-muted' : 'border-border hover:bg-muted/50'
              }`}
            >
              <FileUp className="size-6 text-muted-foreground" aria-hidden />
              {file ? <span className="font-medium">{file.name}</span> : <span>Drop a file here, or click to choose one</span>}
              <span className="text-xs text-muted-foreground">CSV or XLSX</span>
            </button>
            <input ref={input} type="file" accept={ACCEPT} className="sr-only" tabIndex={-1} onChange={(e) => {
                pick(e.target.files?.[0])
                e.target.value = '' // so a corrected copy of the same file can be picked again
              }} />
            <div className="grid gap-4 sm:grid-cols-2">
              <div className="grid gap-1.5">
                <Label htmlFor="kind">What is in the file?</Label>
                <select
                  id="kind"
                  value={kind}
                  onChange={(e) => setKind(e.target.value as Kind)}
                  className="h-8 rounded-lg border border-input bg-background px-2 text-sm outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
                >
                  {KINDS.map((k) => (
                    <option key={k} value={k}>
                      {KIND_LABELS[k]}
                    </option>
                  ))}
                </select>
              </div>
              {!target && (
                <div className="grid gap-1.5">
                  <Label htmlFor="name">Dataset name (optional)</Label>
                  <Input id="name" maxLength={200} placeholder={file?.name ?? 'e.g. FY26 ledger'} value={name} onChange={(e) => setName(e.target.value)} />
                </div>
              )}
            </div>
            {existing?.files.some((f) => f.startsWith(`${kind}/`)) && (
              <p className="text-sm text-muted-foreground">This replaces the {kindLabel(kind).toLowerCase()} file that is already in this dataset.</p>
            )}
            {upload.error && <ErrorState error={upload.error} />}
            <div>
              <Button type="submit" disabled={!file || upload.isPending}>
                {upload.isPending ? 'Uploading…' : 'Upload and map columns'}
              </Button>
            </div>
          </form>
        </CardContent>
      </Card>
    </>
  )
}
