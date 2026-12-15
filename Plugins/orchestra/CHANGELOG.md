# Changelog

## 0.5.1

- Build: a background stage agent whose report the host takes through a hand-back tool call (the Claude desktop app's `SubagentHandback`) no longer reads as an empty result; Orchestra finds the report in the agent's transcript.
- Build: `playbook-next --stopped` gives a stage back when its background agent was stopped or killed, so the run no longer waits forever for a stop that never comes.

## 0.5.0

- `/orchestra:info` prints the app's address for this computer and for your phone. The app now stops after ten minutes without a page, not two.
- The app on your phone: `app.phone_access` (off by default) serves it, read only and behind a 6-digit code, on your local network at `app.phone_port`.

## 0.4.0

- Conductor: every question to the user now comes from the conductor, through the question tool; nested sessions send theirs to it.
- Two standing permissions, both off by default: `conduct.merge_without_asking` and `conduct.start_next_without_asking`.
- New app, `/orchestra:open` or the **◆ Orchestra** chip: Home, Runs, Costs, Measurements, Activity and Settings. The settings page is now one of its pages.

## 0.3.0

- New `/orchestra:conduct` skill: a session acts as conductor, starting one nested session per unit of work, relaying between it and you, and checking its report against git and `gh`. Each nested session gets the rules in a brief (`assets/conduct-brief.md`).
- New settings: `conduct.unit`, `conduct.title_pattern`, `conduct.keep_finished`, `conduct.conductor_does_no_work`, in a **Conductor** group on the settings page.

## 0.2.1

- `/orchestra:build` works when the host runs stage agents in the background.

## 0.2.0

- New `/orchestra:build`: the staged playbook for one change in place in a git repository.
