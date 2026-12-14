import { Link } from 'react-router'
import { Empty, ErrorState, PageHeader } from '@/components/states'
import { Button, buttonVariants } from '@/components/ui/button'
import { useTitle } from '@/lib/use-title'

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

/** A page crashed, or its code could not be loaded (after an update, or offline). */
export function RouteError() {
  useTitle('Something went wrong')
  return (
    <div className="p-4">
      <ErrorState
        error={new Error('This page could not be shown')}
        action={
          <Button variant="outline" size="sm" onClick={() => window.location.reload()}>
            Reload
          </Button>
        }
      />
    </div>
  )
}

export function NotFound() {
  return (
    <>
      <PageHeader title="Page not found" description="The link may be old, or mistyped." />
      <Link to="/" className={buttonVariants({ variant: 'outline' })}>
        Back to the overview
      </Link>
    </>
  )
}
