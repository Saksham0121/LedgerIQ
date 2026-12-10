import { Link } from 'react-router'
import { Empty, PageHeader } from '@/components/states'

export function Placeholder({ title }: { title: string }) {
  return (
    <>
      <PageHeader title={title} />
      <Empty title={`${title} is on its way`}>
        <p className="text-sm text-muted-foreground">This page arrives in a later build.</p>
      </Empty>
    </>
  )
}

export function NotFound() {
  return (
    <Empty title="Page not found">
      <Link to="/" className="text-sm underline underline-offset-4">
        Back to the overview
      </Link>
    </Empty>
  )
}
