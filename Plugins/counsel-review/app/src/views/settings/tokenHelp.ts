/** What each Git token needs, as the old page words it (the product's name as people read it). */
export interface TokenHelp {
  title: string
  lead: string
  make: string
  makeText: string
  perms: [string, [string, string][]][]
  foot: string
}

export const TOKEN_HELP: Record<'github' | 'gitlab', TokenHelp> = {
  github: {
    title: 'GitHub token',
    lead: 'Optional. Counsel Review reaches GitHub through gh, which uses your gh auth login. A token here takes its place for Counsel Review only (as GH_TOKEN), for github.com.',
    make: 'https://github.com/settings/personal-access-tokens/new',
    makeText: 'Create a fine-grained token on GitHub',
    perms: [
      ['Fine-grained token (recommended)', [
        ['Resource owner', 'you, or the organization that owns the repositories (an organization may need to approve the token)'],
        ['Repository access', 'Only select repositories: the ones you review (or All repositories)'],
        ['Pull requests: Read and write', 'read each PR, its changes and its comments, and post your review (comments, approve, request changes). Read-only is enough if you never post'],
        ['Contents: Read-only', 'clone the repository when you review a PR with no local copy'],
        ['Metadata: Read-only', 'required by GitHub; it is added for you'],
      ]],
      ['Classic token', [
        ['repo', 'all of the above, on public and private repositories'],
        ['public_repo', 'instead of repo, if you only review public repositories'],
      ]],
    ],
    foot: 'Nothing else is needed: no Administration, Actions, Workflows, Issues write or account permissions. For GitHub Enterprise Server, use gh auth login there instead.',
  },
  gitlab: {
    title: 'GitLab token',
    lead: 'Optional. Counsel Review reaches GitLab through glab, which uses your glab auth login. A token here takes its place for Counsel Review only (as GITLAB_TOKEN). glab sends it to gitlab.com, and to a self-hosted server only once you have run glab auth login --hostname <server> there.',
    make: 'https://gitlab.com/-/user_settings/personal_access_tokens',
    makeText: 'Create a personal access token on gitlab.com',
    perms: [
      ['Personal access token scopes', [
        ['api', 'read each MR, its changes and its comments, post comments and approve; also lets glab clone the project'],
        ['read_api + read_repository', 'instead of api, if you never post: reading MRs and cloning only'],
      ]],
      ['Your role on the project', [
        ['Reporter or higher', 'to comment on a merge request'],
        ['Developer or higher', 'to approve one (unless the project lets Reporters approve)'],
      ]],
    ],
    foot: 'No other scope is needed: not write_repository, read_user, sudo or admin_mode.',
  },
}
