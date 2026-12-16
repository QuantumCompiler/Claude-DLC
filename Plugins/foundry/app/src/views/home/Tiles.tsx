import { Grid } from '@ink/react'
import { PHONE_RO } from '../../api'
import { LinkCard } from './LinkCard'

const TILES = [
  { title: 'New Review', href: '#/reviews/new', text: 'A branch of any repository, or a PR/MR link, with a routine.' },
  { title: 'Reviews', href: '#/reviews', text: 'Every review so far, with its findings, the hunter’s plan and the report.' },
  { title: 'Automation', href: '#/automation', text: 'Your automatic review policies: let Counsel Review review requests for you by your rules: which repositories, what to post, when to approve.' },
  { title: 'Routines & Skills', href: '#/routines', text: 'What each routine runs, and every review skill in full.' },
  { title: 'Create', href: '#/create', text: 'A chat that makes a new review skill.' },
  { title: 'Store', href: '#/store', text: 'Every review skill and routine, to install, update or remove.' },
  { title: 'Settings', href: '#/settings', text: 'The default mode, models, review requests, GitLab hosts, signature and Git tokens.' },
]

/** One tile for each view. In look-only mode on the phone, Create is not offered. */
export function Tiles() {
  return (
    <Grid>
      {TILES.filter(t => !(PHONE_RO && t.href === '#/create')).map(t => (
        <LinkCard key={t.href} href={t.href} title={t.title}>
          <span style={{ color: 'var(--ink-text-dim)' }}>{t.text}</span>
        </LinkCard>
      ))}
    </Grid>
  )
}
