import { Grid, Section, Stack } from '@ink/react'
import { PHONE, PHONE_RO } from '../../api'
import { LinkCard } from './LinkCard'

const GROUPS = [
  { name: 'Build', tiles: [
    { title: 'New build', href: '#/implement/new', text: 'An issue, a ticket or a change in your own words, built here in stages.' },
    { title: 'Build runs', href: '#/implement', text: 'Every build and port, with its report, checks, reviews and change.' },
    { title: 'Build routines & skills', href: '#/implement/routines', text: 'The build routines, build skills and rules files a build can use.' },
  ] },
  { name: 'Counsel Review', tiles: [
    { title: 'New review', href: '#/reviews/new', text: 'A branch of any repository, or a PR/MR link, with a routine.' },
    { title: 'Reviews', href: '#/reviews', text: 'Every review so far, with its findings, the hunter’s plan and the report.' },
    { title: 'Automation', href: '#/reviews/automation', text: 'Your automatic review policies: let Counsel Review review requests for you by your rules: which repositories, what to post, when to approve.' },
    { title: 'Review routines & skills', href: '#/reviews/routines', text: 'What each review routine runs, and every review skill in full.' },
  ] },
  { name: 'Shared', tiles: [
    { title: 'Create', href: '#/create', text: 'A chat that makes a build routine, build skill, rules file, review skill or routine, and more.' },
    { title: 'Store', href: '#/store', text: 'Shared review skills and routines, to install, update or remove.' },
    { title: 'Projects', href: '#/settings/projects', text: 'Every repository with builds or reviews.' },
    { title: 'Settings', href: '#/settings', text: 'The default mode, models, review requests, GitLab hosts, signature and Git tokens.' },
  ] },
]

/** One tile for each page, by side. On a phone a build can't be started, and in look-only mode Create is not offered. */
export function Tiles() {
  const hidden = (href: string) => (PHONE && href === '#/implement/new') || (PHONE_RO && href === '#/create')
  return (
    <Stack gap={5}>
      {GROUPS.map(g => (
        <Section key={g.name} title={g.name}>
          <Grid>
            {g.tiles.filter(t => !hidden(t.href)).map(t => (
              <LinkCard key={t.href} href={t.href} title={t.title}>
                <span style={{ color: 'var(--ink-text-dim)' }}>{t.text}</span>
              </LinkCard>
            ))}
          </Grid>
        </Section>
      ))}
    </Stack>
  )
}
