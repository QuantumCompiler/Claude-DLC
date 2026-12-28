import { useState } from 'react'
import { Badge, Banner, Button, Card, CollapsibleSection, Segmented, Stack } from '@ink/react'
import { apiPath, useLoad } from '../api'
import { Desk } from '../components/Desk'
import { Failed, Loaded } from '../components/Loaded'
import { NoRows, ProjectView } from '../components/ProjectView'
import { Plain, Prose } from '../components/Text'
import { Words } from '../components/Words'
import type { Project } from '../project'
import { go } from '../router'
import type { Choice, DesignItem, DesignRow } from '../types'

// a ticket that cannot be read has its number for a title
const label = (d: { number: string | null; title: string }) =>
  d.number ? (d.title === d.number ? `#${d.number}` : `#${d.number} ${d.title}`) : d.title

function ChoiceBadge({ choice }: { choice: Choice }) {
  if (choice.state === 'waiting') return <Badge tone="warn">Waiting for your choice</Badge>
  if (choice.state === 'chosen') return <Badge tone="ok">Chosen: {choice.letter}</Badge>
  if (choice.state === 'unknown') return <Badge tone="warn">Cannot tell</Badge>
  return <Badge>{choice.state === 'no-screens' ? 'No screen' : 'Not chosen'}</Badge>
}

/** The mockups side by side, and the words for the one picked. The page records nothing. */
function Directions({ design, projectName }: { design: DesignItem; projectName: string }) {
  const [pick, setPick] = useState('')
  const [full, setFull] = useState('')  // the letter of the direction that has the whole row
  const { choice } = design
  const waiting = choice.state === 'waiting'
  const chosen = choice.state === 'chosen'
  // A waiting flow is answered in its session. Otherwise `record` must take the letter; a ticket with no screen or
  // one that cannot be read gets no words.
  const offered = waiting || (design.recordable && choice.state !== 'no-screens')
  const options = offered
    ? design.directions.filter(d => d.named && d.exists && !(chosen && d.letter === choice.letter))
    : []
  const picked = options.some(d => d.letter === pick) ? pick : ''
  const ticket = design.number ?? design.id
  const words = waiting
    ? `Ticket ${ticket}: I choose direction ${picked}. Answer the waiting design question (flow run ${choice.run_id}) with ${picked}.`
    : `/atelier:design Record direction ${picked} as my choice for ticket ${ticket}.`

  const picker = options.length > 0 && (
    <Stack gap={3}>
      <Stack row wrap align="center" gap={2}>
        <span>Pick a direction</span>
        <Segmented label="Pick a direction" value={picked} onChange={setPick}
          options={options.map(d => ({ value: d.letter, label: d.letter }))} />
      </Stack>
      {!picked && <p className="dim">The words to copy appear here once you pick.</p>}
      {picked && (
        <Words words={words}
          heading={waiting ? 'Say this in the session that is asking' : `Say this in a session in ${projectName}`}
          note={waiting
            ? 'This page records nothing. The flow records your answer in the ticket. You can add "Because …" after the words.'
            : 'This page records nothing. You can add "Because …" after the words.'}
          after={waiting
            ? 'Copied. Paste it into the session, then refresh this page.'
            : 'Copied. Paste it into a session, then refresh this page.'} />
      )}
    </Stack>
  )

  return (
    <Stack gap={4}>
      {design.directions.length > 0 && (
        <div className="sides">
          {design.directions.map(d => (
            <Card key={d.letter}
              className={['side', d.letter === picked && 'picked', d.letter === full && 'full'].filter(Boolean).join(' ')}>
              <Stack gap={2}>
                <Stack row wrap align="center" gap={2}>
                  <strong>{d.letter}{d.name ? ` · ${d.name}` : ''}</strong>
                  {d.letter === choice.letter && <Badge tone="ok">Chosen</Badge>}
                  {!d.named && <Badge>Not named in the README</Badge>}
                  {d.exists && d.html !== null && (
                    <Button aria-label={`${d.letter === full ? 'Shrink' : 'Enlarge'}: direction ${d.letter}`}
                      onClick={() => setFull(d.letter === full ? '' : d.letter)}>
                      {d.letter === full ? 'Shrink' : 'Enlarge'}
                    </Button>
                  )}
                </Stack>
                {!d.exists
                  ? <Banner tone="warn"><span className="wrap">{d.error ?? `There is no file ${d.path}.`}</span></Banner>
                  : d.html === null
                    ? <Banner tone="bad"><span className="wrap">{d.error ?? `Could not read ${d.path}.`}</span></Banner>
                    : <iframe className="mockup" title={`Mockup ${d.letter}${d.name ? `, ${d.name}` : ''}`} sandbox="" srcDoc={d.html} />}
                {d.for && <span className="small">For: {d.for}</span>}
                {d.differs && <span className="small dim">Differs: {d.differs}</span>}
              </Stack>
            </Card>
          ))}
        </div>
      )}
      {chosen
        ? options.length > 0 && (
          <CollapsibleSection title="To change it" defaultOpen={false}>{picker}</CollapsibleSection>
        )
        : picker}
      {choice.state === 'not-chosen' && !design.recordable && design.directions.length > 0 && (
        <p className="dim">
          There is nothing to record yet: it needs a queue ticket with one Design section and at least two directions,
          each with its file.
        </p>
      )}
    </Stack>
  )
}

function Design({ project, projectName, id }: { project: string; projectName: string; id: string }) {
  const load = useLoad<DesignItem>(apiPath('item', project, { kind: 'design', id }))
  return (
    <Loaded load={load} what="the design and its mockups">
      {design => {
        const { choice } = design
        return (
          <>
            <Stack row wrap align="center" gap={2} className="between">
              <h2 className="wrap">{label(design)}</h2>
              {choice.state === 'waiting' && <Badge tone="warn">A flow is waiting</Badge>}
              {choice.state === 'chosen' && <Badge tone="ok">Chosen: {choice.letter}{choice.name ? `, ${choice.name}` : ''}</Badge>}
              {choice.state === 'not-chosen' && <Badge>Not chosen</Badge>}
              {choice.state === 'no-screens' && <Badge>No screen</Badge>}
            </Stack>
            {design.error && <Failed onRetry={load.retry}>{design.error}</Failed>}
            {choice.state === 'unknown' && <Banner tone="warn"><span className="wrap">{choice.label}</span></Banner>}
            {choice.state === 'waiting' && choice.letter && <p>Chosen before: {choice.letter}{choice.name ? `, ${choice.name}` : ''}.</p>}
            {choice.why && <p className="wrap">Why: {choice.why}</p>}
            {choice.state === 'no-screens' && (
              <p>The design says this ticket has no screen, so there is nothing to choose.</p>
            )}
            <Directions design={design} projectName={projectName} />
            {design.section !== null && (
              <CollapsibleSection title="Design">
                <Card className="document">
                  <Stack gap={3}>
                    <p className="path">{design.ticket}</p>
                    {/* more than one `## Design` heading: the server sends the whole ticket */}
                    {design.error?.includes('more than one `## Design` section')
                      ? <Plain text={design.section} />
                      : <Prose text={design.section} />}
                  </Stack>
                </Card>
              </CollapsibleSection>
            )}
            {design.readme !== null && design.error?.includes('README.md: does not follow the format') && (
              <Card className="document">
                <Stack gap={3}>
                  <p className="path">{design.folder}/README.md</p>
                  <Plain text={design.readme} />
                </Stack>
              </Card>
            )}
            {design.flow && <div><Button onClick={() => go('flows', design.flow)}>Flow: {design.flow}</Button></div>}
          </>
        )
      }}
    </Loaded>
  )
}

export function Designs({ project, selected }: { project: Project; selected: string }) {
  return (
    <ProjectView title="Designs" subtitle="Each ticket’s design and mockups." what="tickets, mockups and waiting flows"
      things="designs" project={project}>
      {(listing, retry) => (
        <>
          {!listing.records.complete && (
            <Banner tone="warn" action={<Button onClick={retry}>Retry</Button>}>
              {listing.records.note ?? 'Some run records cannot be read'}, so it cannot be told for every ticket whether a
              flow is waiting.
            </Banner>
          )}
          {listing.designs.length === 0
            ? (
              <NoRows unsure={listing.problems.length > 0} title="No designs yet">
                A ticket appears here once it has a design. Ask for one with <code>/atelier:design</code>.
              </NoRows>
            )
            : (
              <Desk<DesignRow> rows={listing.designs} title={label} below={r => <ChoiceBadge choice={r.choice} />}
                broken={r => r.error !== null && r.choice.label.startsWith('Cannot be told: the ticket')}
                heading="Ticket" caption="Designs" backLabel="All tickets" selected={selected}
                onSelect={id => go('designs', id)}
                document={r => (
                  <Design project={listing.key} id={r.id}
                    projectName={listing.project.split(/[\\/]/).filter(Boolean).pop() ?? 'this project'} />
                )} />
            )}
        </>
      )}
    </ProjectView>
  )
}
