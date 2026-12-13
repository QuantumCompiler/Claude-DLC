---
name: ci-workflows
applies: GitHub Actions workflows, GitLab CI files, other CI/CD pipeline configuration, and the scripts they run
enabled: true
version: 1.0.0
author: QuantumCompiler
min-plugin: 0.2.0
---
# CI workflows

Find pipeline changes that let untrusted code reach secrets or write access, that make builds unreproducible, or that quietly stop a check from checking.

## Investigate

- Read each changed workflow or pipeline whole: its triggers, permissions, jobs and the scripts its steps run.
- Triggers and trust: does a job run code from a pull request (checking out its head, running its scripts or build) under a trigger that has secrets or a write token, such as `pull_request_target` or `workflow_run` in GitHub Actions? Do fork pull requests reach protected variables?
- Injection: is untrusted text (a PR title or body, branch name, commit message, issue comment) put directly into a `run:` script through `${{ }}` instead of through an environment variable?
- Permissions: does the workflow set the token's permissions to the least it needs (`permissions: contents: read`), or inherit broad defaults? Does a job get `id-token: write` or deploy rights it doesn't use?
- Pinning: are third-party actions pinned to a full commit SHA, or to a moving tag or branch? Are images and tools pinned?
- Secrets: is a secret printed, written to an artifact or cache, or passed to a step that doesn't need it?
- Gates: does the change make a required check pass without running (`continue-on-error`, `|| true`, a path filter that skips it, a condition that is always false)?
- Caches and artifacts: can a cache written by an untrusted job be restored by a trusted one?

## Levels

- **Critical**: untrusted code can read secrets or gets a write token; script injection from PR or issue text; a deploy job any contributor can trigger.
- **Medium**: actions or images pinned to moving tags; broader token permissions than needed; a required check that can silently pass.
- **Low**: missing timeouts or concurrency limits; caches keyed loosely enough to restore stale results.

## Not a finding

- The code the pipeline builds or tests: other review skills cover it.
- First-party actions from the platform itself (`actions/checkout`) pinned to a major version, when the repository's policy allows it.
- Speed and cost of the pipeline, unless the change makes it fail or time out.

## Example

```json
{
  "level": "critical",
  "title": "PR title is executed in a privileged workflow",
  "file": ".github/workflows/label.yml",
  "start_line": 19,
  "end_line": 19,
  "blurb": "The step runs `echo \"${{ github.event.pull_request.title }}\"` under `pull_request_target`, which has a write token. A PR titled with a quote and a command runs that command with write access to the repository.",
  "beyond_diff": "The job also has the LABELER_TOKEN secret in its environment.",
  "fix": "env:\n  TITLE: ${{ github.event.pull_request.title }}\nrun: echo \"$TITLE\"",
  "fix_lang": "yaml",
  "confidence": "high"
}
```
