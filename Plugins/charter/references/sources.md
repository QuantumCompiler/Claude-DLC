# Reading the tracker

The builder reads the tracker itself for GitHub, and reads saved search results for Jira. Either way it turns what it read into one plain model (`sources.py`), and stops when the tracker cannot be read.

## GitHub Issues

Needs the `gh` command, signed in, with access to the repository. The builder makes one call for the issues, one per issue for its "blocked by" links, one for the milestones, and, when `merges.repo` is set, one per merged pull request for its commits. Expect a minute or two for fifty issues.

| On the page | Comes from |
|---|---|
| A ticket | An issue; its key is `#12` |
| Its release or standing group | Its milestone's title; the milestone's description is the group's description |
| Blocked by / Blocks | The issue's "blocked by" dependencies |
| In progress, needs a decision, split first, cancelled | Labels (names in `source.labels`); closed as "not planned" is also cancelled |
| Type and priority | A `type:<x>` label and a `p1`/`p2`/`p3` label |
| Build order | Priority, then number |
| Which branch shipped it | A merged pull request with a commit whose subject names the ticket in brackets, `(#12)` |

## Jira

The builder cannot call the Atlassian connector, so the session saves the search results and passes the files. **The ticket text must not pass through the conversation**: a page of issues is hundreds of thousands of characters.

1. Search the whole project in rank order, fifty at a time, with the connector's Jira search tool:
   - `jql`: `project = <KEY> ORDER BY rank ASC` (add `AND labels = <label>` to scope one application; then also fetch the epics, which may not carry the label)
   - `fields`: `summary, status, issuetype, labels, parent, issuelinks, description, resolutiondate, updated, priority`
   - `view`: `full`; `maxResults`: `50`
2. A result this large is not shown: the tool reports that it was **saved to a file** and gives the path. That file is the page of results. Copy it into the scratch folder (`jira-1.json`). If a small result comes back in the conversation instead, write it to a file unchanged.
3. Read `issues.pageInfo.hasNextPage` and `issues.pageInfo.endCursor` from the saved file with a one-line script (the tickets are under `issues.nodes`), and repeat with `nextPageToken` until the last page.
4. Build with `--tickets jira-1.json jira-2.json ...`. Epics and their children must both be in the files.

Results from Jira's own REST search have the same fields and are accepted too (`{"issues": [...]}`). So is either shape wrapped in `"data"` (`{"data": {"issues": [...]}}` or `{"data": {"issues": {"nodes": [...]}}}`), as some connector results are saved; read the `pageInfo` of such a file under `data.issues`.

| On the page | Comes from |
|---|---|
| A ticket | Every issue that is not an epic; its key is `ACM-12` |
| Its release or standing group | The epic above it, by the epic's summary (`v0.2.0`, `Maintenance: Backend`); a subtask takes its parent's. The epic's description is the group's description (one that comes back as HTML is converted first) |
| Blocked by / Blocks | Issue links of type `Blocks` |
| In progress | The status category "in progress" |
| Closed | The status category "done"; cancelled when labelled so |
| Needs a decision, split first | Labels |
| Type and priority | The issue type; the priority's name unless it is a quiet one |
| Build order | Rank: the order of the search results |
| Body | The description. Jira answers in markdown with each coloured panel flattened to a `## ` heading; `panels` draws those sections as panels again. A body that comes back as HTML, even only inline tags, is converted first. A `/browse/ACM-12` address, here or in an epic's description, shows as its key |
| Which branch shipped it | As for GitHub: a merged pull request whose commit subject names the key in brackets, `(ACM-12)` |

In the roadmap and the record of finished work, a Jira project names tickets by key: `[ACM-12](https://acme.atlassian.net/browse/ACM-12)` and a heading ending `(ACM-12)`.

## The model

`--dump model.json` writes what was read; `--model model.json` builds from it without the tracker. Use the pair for tests and for replaying a build while changing the page's shape, never for a build that will be published after tickets changed.

```json
{"source": {"kind": "github", "name": "GitHub"},
 "tickets": [{"key": "#12", "title": "…", "url": "…", "open": true, "cancelled": false,
              "in_progress": false, "needs_decision": false, "split_first": false,
              "kind": "story", "priority": "p2", "order": [1, 12], "group": "v0.2.0",
              "labels": ["…"], "body": "markdown", "blocked_by": ["#9"],
              "closed_at": "", "updated_at": "2026-01-02T00:00:00Z"}],
 "groups": {"v0.2.0": {"description": "…"}},
 "merges": [{"name": "branch", "title": "…", "number": 3, "url": "…", "merged_at": "…",
             "commits": ["sha"], "tickets": ["#12"]}]}
```

A tracker other than these two can feed the page by writing this model and building with `--model`.
