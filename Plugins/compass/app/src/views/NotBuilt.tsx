import { EmptyState, PageHeader } from '@ink/react'

/** A view the page does not draw yet. */
export function NotBuilt({ title, subtitle }: { title: string; subtitle: string }) {
  return (
    <>
      <PageHeader title={title} subtitle={subtitle} />
      <EmptyState title="Not built yet">This view of the page is not built yet.</EmptyState>
    </>
  )
}
