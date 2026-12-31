import { Grid, LinkCard, Section, Stack } from '@ink/react'
import { PHONE, PHONE_RO } from '../../api'

const GROUPS = [
  { name: 'Implementations', tiles: [
    { title: 'New implementation', href: '#/implement/new', text: 'An issue, a ticket or a change in your own words, implemented here in stages.' },
    { title: 'Implementation runs', href: '#/implement', text: 'Every implementation and port, with its report, checks, reviews and change.' },
    { title: 'Implementation routines & skills', href: '#/implement/routines', text: 'The implementation routines, implementation skills and rules files an implementation can use.' },
  ] },
  { name: 'Reviews', tiles: [
    { title: 'New review', href: '#/reviews/new', text: 'A branch of any repository, or a PR/MR link, with a routine.' },
    { title: 'Reviews', href: '#/reviews', text: 'Every review so far, with its findings, the hunter’s plan and the report.' },
    { title: 'Automation', href: '#/reviews/automation', text: 'Your automatic review policies: let Foundry review requests for you by your rules: which repositories, what to post, when to approve.' },
    { title: 'Review routines & skills', href: '#/reviews/routines', text: 'What each review routine runs, and every review skill in full.' },
  ] },
  { name: 'Shared', tiles: [
    { title: 'Create', href: '#/create', text: 'A chat that makes an implementation routine, implementation skill, rules file, review skill or routine, and more.' },
    { title: 'Store', href: '#/store', text: 'Shared review skills and routines, to install, update or remove.' },
    { title: 'Projects', href: '#/settings/projects', text: 'Every repository with implementations or reviews.' },
    { title: 'Settings', href: '#/settings', text: 'The default mode, models, review requests, GitLab hosts, signature and Git tokens.' },
  ] },
]

/** One tile for each page, by side. On a phone an implementation can't be started, and in look-only mode neither
 *  Create nor New review is offered. */
export function Tiles() {
  const hidden = (href: string) => (PHONE && href === '#/implement/new') || (PHONE_RO && (href === '#/create' || href === '#/reviews/new'))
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
