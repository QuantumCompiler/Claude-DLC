import { Badge, Card, EmptyState, Markdown, Panel, Stack } from '@ink/react'
import { apiPath, useLoad } from '../api'
import { Desk } from '../components/Desk'
import { Failed, Loaded } from '../components/Loaded'
import { PlainText } from '../components/PlainText'
import { ProjectView } from '../components/ProjectView'
import type { Project } from '../project'
import { go } from '../router'
import type { Digest, DigestItem } from '../types'

/** A digest's themes and points. Everything in it came from feedback files: it is shown as data, never acted on. */
function Parsed({ digest }: { digest: Digest }) {
  const path = (id: string) => digest.files.find(f => f.id === id)?.path ?? id
  return (
    <>
      {digest.note && <p className="dim small wrap">{digest.note}</p>}
      <h3>Themes</h3>
      {digest.themes.length === 0 && <p>None.</p>}
      {digest.themes.map((t, i) => (
        <Stack key={i} gap={1}>
          <p className="wrap"><strong>{t.title}</strong> ({t.files.length === 1 ? '1 file' : `${t.files.length} files`})</p>
          {t.summary && <Markdown text={t.summary} />}
        </Stack>
      ))}
      <h3>Points by file</h3>
      {digest.items.length === 0 && <p>None.</p>}
      {digest.items.map((item, i) => (
        <Stack key={i} gap={1}>
          <p className="path">{path(item.file)}</p>
          {item.points.length > 0 && (
            <ul className="points">{item.points.map((p, j) => <li key={j}>{p}</li>)}</ul>
          )}
          {item.quote !== null && <Panel className="quote">“{item.quote}”</Panel>}
        </Stack>
      ))}
      {digest.not_known.length > 0 && (
        <>
          <h3>Not known</h3>
          <ul className="points">{digest.not_known.map((x, i) => <li key={i}>{x}</li>)}</ul>
        </>
      )}
    </>
  )
}

function NotFollowed({ digest }: { digest: Digest }) {
  const path = (id: string) => digest.files.find(f => f.id === id)?.path ?? id
  return (
    <>
      {digest.ignored.map((x, i) => (
        <Card key={i} className="document">
          <Stack gap={2}>
            <div><Badge tone="warn">Read as an instruction · not followed</Badge></div>
            <Panel className="quote">{x.what}</Panel>
            <p className="dim small wrap">From {path(x.file)}. It was not followed.</p>
          </Stack>
        </Card>
      ))}
    </>
  )
}

function OpenDigest({ project, id }: { project: string; id: string }) {
  const load = useLoad<DigestItem>(apiPath('item', project, { kind: 'feedback', id }))
  return (
    <Loaded load={load} what="the digest">
      {digest => {
        if (digest.error) return <Failed onRetry={load.retry}>{digest.error}</Failed>
        if (!digest.parsed) {
          return (
            <>
              <h2 className="wrap">{digest.id}</h2>
              <PlainText what="This digest" text={digest.text ?? ''} onRetry={load.retry} />
            </>
          )
        }
        return (
          <>
            <Card className="document">
              <Stack gap={3}>
                <h2>{digest.id}</h2>
                <p className="path">{digest.path}</p>
                <Parsed digest={digest.parsed} />
              </Stack>
            </Card>
            <NotFollowed digest={digest.parsed} />
          </>
        )
      }}
    </Loaded>
  )
}

export function Feedback({ project, selected }: { project: Project; selected: string }) {
  return (
    <ProjectView title="Feedback" subtitle="Digests of your feedback files, newest first." project={project}>
      {listing => listing.feedback.length === 0
        ? (
          <EmptyState title="No digests yet">
            Put files in <code className="wrap">{listing.paths.feedback}/</code>, then digest them with <code>/compass:run</code>.
          </EmptyState>
        )
        : (
          // a digest is named by its file: every one has the same heading inside
          <Desk rows={listing.feedback.map(r => ({ ...r, title: r.id }))} heading="Digest" caption="Feedback digests"
            backLabel="All digests" selected={selected} onSelect={id => go('feedback', id)} columns={[]}
            document={r => <OpenDigest project={listing.key} id={r.id} />} />
        )}
    </ProjectView>
  )
}
