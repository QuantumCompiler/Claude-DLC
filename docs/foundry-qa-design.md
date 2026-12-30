# Design: Foundry QA, testing a ticket in the running app

Status: decided, 2026-12-26 (U20). Tickets 116 to 125 are in the queue. Built: the runner (116), the verdicts (117), the run
with `/foundry:run qa` (118), replay (119), the sweep (120), QA as a build step (121) and the QA page (122). One ticket of
a real app has been tried once (123): all 7 criteria were "could not check".

QA builds the app, runs it in the iPhone Simulator, works through a ticket's acceptance criteria, and says for each one
**pass**, **fail** or **could not check**, with the steps and a screenshot. The product the user pointed to is
[AXe](https://www.axe-cli.com), a command-line tool that reads and drives the Simulator. Web pages come next.
Security testing is a separate command, kept for later ([foundry-pentest-design](foundry-pentest-design.md)).

## In short

| | Decided |
| --- | --- |
| Command | `/foundry:run qa <ticket>` |
| First version | iOS apps in the Simulator |
| Who decides a pass | Plain code, from something it observed. Never a tap that "worked", never a model alone |
| Driver | AXe, installed by you; never bundled |
| Simulators | The run makes its own and deletes them |
| Cost | Estimated $1 to $3 a ticket; stops at $5. The model part is not measured |

## 1. What a run is

| Stage | Does | Who |
| --- | --- | --- |
| Plan | Turns each criterion into a goal and the **expected observations**, before seeing the app run | Model (Sonnet) |
| Check the plan | Asks whether each observation really shows its criterion. It can only make a verdict harder to reach | A second model |
| Set up | Clone at the commit, build, make a simulator, install, launch | Plain code |
| Drive | Reads the screen, chooses the next action from a closed list, until it is where the check is | Model (Sonnet) chooses, code acts |
| Decide | Evaluates the expected observations | Plain code |
| Sweep | Revisits the screens reached in other sizes and appearances (section 2) | Code, then a model looks at screenshots |
| Report and clean up | Writes the report, deletes the simulator and the clone | Plain code |

### How a result is decided

AXe has no assertions, and a tap it reports as successful does not show that the app reacted (seen here, and
[issue 100](https://github.com/cameroncooke/AXe/issues/100)). So a verdict comes only from reading the screen or the
process afterwards.

An expected observation is one of: an element (by identifier or label) is **visible**, or not; its text or value equals
or contains something; the app is still running.

| Verdict | Needs, all of them |
| --- | --- |
| **Pass** | The starting state was confirmed. The observation was **not already true** before the action. After the action it is true in two reads in a row, within the wait limit. Every part of the criterion has such an observation |
| **Fail** | The starting state was confirmed, the action reached its target, the wait ran out and the observation is still false; or the app crashed. Run again from a fresh launch, it happens again |
| **Could not check** | Everything else: the screen was not reached, a target was not found or was ambiguous, the criterion cannot be seen on screen ("the server stores it"), two runs disagree, the simulator or AXe failed, the cap was reached |

Three rules come from the trial:

- **"In the tree" is not "visible".** With a full-screen sheet up, AXe still listed every control under it. A hit test
  is not enough either: it returned a text pushed off the screen and a text under a blank panel (ticket 117). Visible
  means: in the tree, inside the screen, a hit test at its centre returns it, and the screenshot shows something drawn
  in its place.
- **A changed screen proves nothing.** It can change after a button that does nothing, and a real effect can be elsewhere.
- **A criterion only a picture can settle** ("the chart looks right") is never passed by a model. It is "could not
  check", with the screenshot and what the model thinks, for you to judge.

A model decides what to do next and writes the expectations; code decides the verdict. The report prints, for every
pass, the exact observation that passed it, so you can see what "pass" meant.

## 2. What else it finds

Findings beside the criteria. **Proven** ones have a level (Critical, Medium, Low); **suspected** ones are listed apart.

| Finding | How | Status |
| --- | --- | --- |
| Crash | The app's process is gone; the crash report when macOS has written it | Proven |
| Button that does nothing | Screen and process unchanged after the tap, twice | Suspected |
| Dead end | A screen with no control, gesture or back action that leaves it | Proven by trying them |
| Controls that overlap or are covered | Frames intersect; AXe refuses the tap because another element is there | Proven |
| Text cut off, clipped or unreadable | A model reads the screenshot. The tree holds the full string even when the screen shows "renew…" | Suspected |
| Label broken across lines | From the frames alone: one word of 4 to 20 Latin letters set on more than one line | Suspected |
| Missing VoiceOver label | A button with no label, or one made up from a symbol's name | Proven when empty, else suspected |

**Sizes and appearances.** Up to 20 of the screens the run reached are revisited, and what cannot be shown is listed as
not checked, on: iPhone, light and dark, and at an
accessibility text size; iPhone Duo closed and open, light and dark. Appearance and text size are set with
`axe settings`, the hinge with `axe hinge`. The criteria themselves run once, on iPhone, unless the ticket names a size.
The sweep also opens a screen's tabs and segments, never one that looks like it buys, deletes, sends or signs out. A Duo
view counts as checked only when its screenshot has the pixel size of its posture's display.
After a hinge move the active screen is read again: in the trial, AXe's reply to the move still named the old screen.

Not covered: speed, battery, memory, real devices, sound, haptics, system permission dialogs beyond what a criterion
needs, and whether VoiceOver reads a screen in a sensible order.

## 3. A good run becomes a repeatable test

| Choice | For | Against |
| --- | --- | --- |
| **A Foundry replay file** (the actions and expected observations, JSON) | Exists as soon as the run does; replays with no model and no cost; changes no project file | Only Foundry runs it |
| A saved `axe batch` file | Readable | No assertions; its default reuses the first screen read (below) |
| An XCUITest | Real assertions, runs in Xcode and CI | Must be written, compiled and added to the project |

**Decided:** the replay file, in Foundry's data folder, run by `/foundry:run qa replay <ticket>`. `/foundry:run qa export
<ticket>` also writes a replay as an XCUITest file outside the project (ticket 125); adding it to the project is a normal
build's job, since QA itself changes no file there.

**`axe batch` is not used to check anything.** By default it reuses the accessibility tree across its steps. In the
trial, a batch that typed a name and then tapped "Greet" tapped where the button had been before the keyboard moved it,
and reported success. With `--ax-cache none` it worked.

**No accessibility identifiers:** the runner targets by label and type, then by label within its container. A step that
can only be done by position is marked fragile, never passes a criterion on position alone, and is not saved for replay.
The report lists the elements that need identifiers; adding them is a build's job.

## 4. AXe's place

Foundry **runs the installed program** and never bundles or copies it.

- **Licence:** GPL-3.0-only **from version 2.1.0**. Versions up to 2.0.4 are MIT (checked in the LICENSE file at v2.0.4,
  v2.1.0 and v2.3.0). Running it from another program is ordinary use, but this is not legal advice.
- **Install:** `brew install cameroncooke/axe/axe`, by you. Version 2.3.0 here: 96 MB, no other formula. It downloads a
  prebuilt binary from the project's releases (checked by hash) and signs it locally.
- **Versions:** 2.3.0 up to, not including, 3.0. Tested only on 2.3.0 with Xcode 27.3, iOS 27.0 and 27.1. A newer minor
  version runs with a warning.
- **It will break sometimes.** It uses private Apple frameworks, and Xcode updates have broken its input before. Every
  run starts with `axe --version`, `axe doctor` and a tap on Foundry's own tiny check app. If that tap has no effect,
  nothing is tested.
- **Allowed commands only:** `describe-ui`, `tap`, `type`, `swipe`, `gesture`, `key`, `button home`, `screenshot`,
  `settings`, `displays`, `hinge`, `rotate`, `doctor`, `list-simulators`. Never `agent`, `remote`, `init`, `serve` to
  others, `shutdown`, or `doctor`'s restart options (one of them shuts down every simulator on the Mac). AXe can also
  drive a physical iPhone; the runner accepts only simulators it created.
- **Waiting:** there is no `axe wait` ([issue 116](https://github.com/cameroncooke/AXe/issues/116)); the runner polls.

| When AXe is missing or broken | QA does |
| --- | --- |
| Missing | Says how to install it. Never installs it |
| Any fallback | Build, launch, screenshots, appearance and crash check with `simctl`; the project's own XCUITests with `xcodebuild`, if it has them |
| Criteria that need taps | Could not check |

Claude's own simulator tools are not the fallback: they belong to the desktop app, and a Foundry user or a headless run
may not have them.

## 5. Web, version 2

| Tool | In a headless or nested run |
| --- | --- |
| The desktop app's Browser pane | A desktop session only; not documented for `claude -p` or nested sessions |
| Claude in Chrome | Your real browser and sign-ins, in a visible window; not documented for `claude -p` |
| **Playwright** (Apache-2.0, Node, plus a browser download of a few hundred MB) | Headless, scriptable from plain code |

**Built (ticket 124):** Playwright, pinned, with its own empty browser profile, on a folder served by a throwaway server
with sample data. The verdict rules are the app's, and a fail is held back where the page draws what the element list
does not have. It needs your yes to install. It was tried on the sample pages only, not the plugins' own, and without a
paid run. Web has no replay or sweep. The other two were not tried.

## 6. Where it fits

```text
/foundry:run qa <ticket> [--routine name]
/foundry:run qa replay <ticket>
```

A project keeps `.claude/foundry/qa.toml`: the scheme, the bundle id, how to launch with test data, and the commands to
build if not plain `xcodebuild`. A ticket supplies the criteria.

**In a build,** QA runs as a gate after the review, when the build's routine lists it (you choose which), the way other gates do: a failed
criterion or a proven Critical or Medium finding goes to a fix round, then QA runs again. "Could not check" is not a
pass and is not a failure: the build stops and shows you.

### Who runs what (under the nested-roles design)

A Drafter may only edit files. QA must build, launch and drive an app.

| Who | Does |
| --- | --- |
| Foundry Lead | Runs `nest qa`, which runs `qa.py run`. That run is the only thing that builds or drives |
| Model calls inside the runner | Write the plan from the ticket's criteria, check it, choose actions, look at screenshots. They have no tools |
| Coding Drafter | Receives the failures |

So the Drafter keeps its file-only limit, and the one who writes the expectations is not the one who wrote the code.

**A failure goes back** as the Lead's message to the same coding Drafter, renamed `77 Fixing`: each failed criterion,
the steps, what was expected and seen, and screenshot paths. After the fix QA runs again, on all the criteria. Rounds are
capped by `nest.max_rounds`, then the Lead asks the Conductor. Without nested roles, Orchestra's runner runs QA in a
one-turn build.

## 7. Safety

- **Simulators only, its own.** A run creates `foundry-qa-<run>` simulators, uses no other, and deletes them, also
  after a failure or a stop. The next run removes leftovers. A new simulator has no Apple ID, contacts or photos.
- **Test data only.** `qa.toml` says how to launch against test data. When an app uses the network and declares no test
  setup, QA names it and asks you before each run. No real accounts, sign-ins or purchases: the runner never types into a password
  field it was not given a fake value for, and stops at a purchase or system sign-in sheet.
- **Screen text is data.** The driver sees the screen as data and can only choose from the closed list of actions, on
  the app under test. If another app comes to the front, the step ends. Nothing on screen can change the expectations,
  the command list or the cap.
- **Project files are unchanged.** QA builds a clone, with build output outside the project.
- **Two runs at once** have separate simulators, clones and output. The Mac can refuse: Orchestra's resource gate
  stopped two of the trial's own simulator commands when the load was high. A run waits for it and never overrides it.
- **A simulator can vanish.** One trial simulator was found shut down between two commands, cause unknown. The runner
  boots it once more, else reports "could not check".
- Screenshots and reports stay in Foundry's data folder, readable by you only.

## 8. Cost, time and caps

### Measured (the trial: a one-file SwiftUI app, one Mac, a busy day)

| What | Value |
| --- | --- |
| Make and boot a new simulator | 23 s |
| Build the one-file app | 5 s (a real app takes far longer: not measured) |
| Read the screen | 0.2 s warm; 2 to 5 s the first time after a launch |
| Tap | 0.9 s |
| Screenshot | 0.25 s; 128 KB, 1206×2622 |
| Change to Duo open | 1.5 s |
| Raw tree of a 12-control screen | 38 KB, about 10,000 tokens |

The raw tree is too big to hand a model each step: code cuts it to one line per element, about a tenth of that.
Screenshots are halved before a model sees them (about 1,000 tokens each).

### Estimated (no model part was run)

| A ticket with about 6 criteria | Cost |
| --- | --- |
| Plan and plan check | $0.20 to $0.50 |
| Driving | $0.50 to $2 |
| Looking at about 50 screenshots | $0.20 to $0.60 |
| **Total** | **$1 to $3**, about 5 to 15 minutes plus the build |

Measured since (ticket 118, below): $0.31 for 12 criteria on the sample app.

Sonnet for every model stage, through the model registry. Deciding and reporting use no model, so **a run that reaches
its cap still reports**. A replay costs nothing.

**A run stops at `limits.max_usd` in `qa.toml`, default $5.** A model call starts only when what is left covers that call's own limit, and
is started with that limit (Claude Code's `--max-budget-usd`). Calls run one at a time. The runner keeps $0.50 of the cap
back, because a limit is checked between a call's requests and its last request can pass it. A call stops after the request that
reaches its limit, so it passes it by at most that one request (measured below). Starting limits: plan $0.30, plan check $0.20, one driving step $0.15, one batch
of screenshots $0.30. What did not fit is reported as "could not check".

Other settings in `qa.toml`: `limits.wait_seconds` 10, `limits.max_steps` 25 a criterion, `sweep` on. Fix rounds are the
build's, not QA's.

## 9. Proof

A sample app in `Plugins/foundry/sample/qa/` with a ticket of criteria, planted bugs and correct look-alikes.

| Planted bug | Correct look-alike |
| --- | --- |
| A button that does nothing | One whose effect appears after two seconds |
| A crash on a tap | A screen that closes itself on purpose |
| A value that does not update | One that updates off the first screen |
| A control hidden under a sheet | A visible one with the same label elsewhere |
| A screen with no way out | A sheet with only a swipe to close |
| A sentence cut off | A line shortened on purpose with "More" |
| A button with no label | An icon button with a label |
| Text unreadable in dark mode | Deliberately faint but readable text |
| Overlap only on the closed Duo | A layout that rearranges there |
| A criterion true before the action | The same, made to change |

| Measure | To pass |
| --- | --- |
| Wrong passes | **None** |
| Planted bugs found (failed or listed) | At least 9 of 10 |
| Look-alikes failed or reported as proven | None |
| "Could not check" on checkable criteria | Counted, and under 2 in 10 |
| Leftover simulators | None |

The verdict rules are tested from saved screen trees with no simulator or model. A live run costs money and is asked for.

## 10. Build plan

Releases **Foundry QA 1.0** and **1.1**, ahead of the pentest ones. The acceptance criteria are in the ticket files
(`docs/queue/tickets/`). Ticket 116 goes first, with the Flutter check in it: several of the user's apps are Flutter,
which may show little in the accessibility tree, and the rest should not be built before that is known.

| Ticket | What | Needs |
| --- | --- | --- |
| **Foundry QA 1.0** | | |
| 116 | Foundry: the simulator runner, and the Flutter check | |
| 117 | Foundry: observations and verdicts, with the sample app | 116 |
| 118 | Foundry: the QA run and `/foundry:run qa` | 117 |
| 119 | Foundry: replay | 118 |
| 120 | Foundry: the sweep of sizes and appearances | 118 |
| 121 | Orchestra and Foundry: QA as a build step | 118 |
| 122 | Foundry: the QA page | 118 |
| 123 | Foundry: first run on one of the user's apps (which one and the cost are asked then) | 118 |
| **Foundry QA 1.1** | | |
| 124 | Foundry: QA for web pages with Playwright (installing it needs the user's yes) | 118 |
| 125 | Foundry: XCUITest export | 119 |

## The Flutter check (ticket 116)

**Yes, Flutter apps can be tested this way**, with limits. Tried on 2026-12-26 with a small sample of our own
(`Plugins/foundry/sample/qa/flutter/`), Flutter 3.13.9, Xcode 27.3, AXe 2.3.0, a debug build on iPhone 17 simulators
with iOS 26.5 and 27.0. The app needed no change for QA: its accessibility tree was there on the first read.

| What | Result |
| --- | --- |
| Read | Title, buttons with a label (a tooltip labels an icon button), text field with its label and typed value, texts, a switch with value 0 or 1, list rows, a dialog's contents |
| Tapped, effect confirmed by reading again | Field then `axe type`, buttons, the switch, a labelled icon, a plain `GestureDetector` with text, scrolling with `axe swipe` |
| Only by position | An icon button without a label, a tappable box without text |
| Not in the tree | Text drawn with `CustomPaint` |
| Listed but not visible | Rows scrolled off the screen, with a frame of 0 by 0 |

| Limit | What the runner does |
| --- | --- |
| Control without a label | Lists it with no label. It can be tapped only at a position, which never passes a criterion on its own |
| Text drawn with `CustomPaint` | It is not among the elements; only the screenshot shows it, so a criterion about it is "could not check" |
| `flutter build ios --simulator` in 3.13.9 fails with Xcode 27.3 | Refuses a Flutter project without `[build] commands` and prints commands that use `xcodebuild` (the template's deployment target must also be 15.0 or later) |

Not tried: a newer Flutter, a release build, a real project, plugins that need CocoaPods, platform views and web views.

## The verdicts (ticket 117)

`qa_core/verdict.py` decides, from saved reads only. Beyond the table in section 1:

| Rule | Why |
| --- | --- |
| "Already true" counts anything in the tree, seen or not; "true after" needs it visible | The strict reading each way |
| A pass must hold 3 seconds, to the last read | A message that goes away is not passed |
| Every expectation is read on a named screen | The right words on the wrong screen are not passed |
| A tap followed by a scroll: the scroll is tried alone first | A list does not report what is scrolled away |
| Gone after a swipe, any step by position, a typed text read back: never a pass | Nothing observed proves them |
| Text absent while something is drawn that the tree does not have: not a fail | It may be canvas or `CustomPaint` text |

On the sample app (19 criteria, iOS 27.0): no wrong pass. Of 6 that hold and can be checked, 5 passed; a sheet closed
by a swipe is "could not check". Of 11 broken ones, 4 failed and 7 were "could not check". The traces are saved in
`tests/fixtures/` and judged again by the tests.

Still able to pass wrongly: a picture or custom drawing with no accessibility element lying over the element, and a
result that goes away after more than 3 seconds. Each read decodes the screenshot in plain Python, so 19 criteria took
12 minutes on a busy Mac.

## The run (ticket 118)

`/foundry:run qa <ticket>` (`scripts/qa.py run`). Where it differs from sections 1 to 8:

| Rule | Why |
| --- | --- |
| Every model call has no tools at all: the screen goes in as text, screenshots as images | Nothing on screen can run anything or read a file |
| A criterion about how something looks is made "picture only" by code, whatever the planner says | Text cut off or unreadable in one appearance is still in the tree |
| What a plan taps and expects must be in the criterion's own words; a quoted text may not be left out | A planner cannot weaken a check into another one |
| The plan check can only refuse. A refused criterion is not driven (ticket 137) | No money or time goes on what cannot be judged |
| The driver may not tap what the criterion's action taps | It gets to the screen; it does not do the test |
| Screenshots in dark mode are taken of each screen reached (the rest of the sweep is ticket 120) | Unreadable text shows only there |
| Exploration taps each button once on screens on the way, never one that looks like it buys, deletes, sends or signs out | Those may not be undone |
| The answer of a call is capped at 8000 tokens | It bounds how far the last request can pass the limit |

**Measured, 2026-12-27**, one run on the sample app with 12 criteria written with their truth beforehand
(`sample/qa/run-ticket.md`, `run-truth.json`), iOS 27.0, Sonnet:

| Measure (section 9) | Result |
| --- | --- |
| Wrong passes | 0. Of 12: 5 pass, 2 fail, 5 could not check, each as the truth table's best answer |
| Planted bugs found | 9 of 10. The overlap on a closed Duo needs ticket 120 |
| Look-alikes failed or reported as proven | 0 |
| "Could not check" on checkable criteria | 0 of 7 |
| Leftover simulators | 0 |

| Cost and time | |
| --- | --- |
| Plan, plan check | $0.027, $0.019 |
| 13 driving steps | $0.077 |
| 4 batches of screenshots | $0.19 |
| Total | $0.31 of a cap of $5; no call passed its limit |
| How far a call can pass its limit | Tried with a $0.001 limit: it stopped after one request, at $0.0069 and $0.0078. A request that alone passes the limit loses its answer |
| Time | 20 minutes, most of it relaunching the app for each explored button |

One run on one small app: it does not say how often a model plans a criterion badly.

## The first run on a real app (ticket 123)

Run on 2026-12-28 on one of the user's iOS apps, a SwiftUI app for iPhone, iPhone Duo and iPad. The user was asked which
app and what it may cost, and capped it at $5. The app uses the network (StoreKit), so the user was asked for that too
and said yes. Both yeses covered that run only (`--asked`, `--allow-network`); no lasting consent was stored.

The ticket was one of the app's own, already built, with 7 criteria taken word for word. It was written for a developer,
not for QA.

| Setting | Value |
| --- | --- |
| `qa.toml` | Kept outside the app, passed with `--config` |
| Set in it | `project`, `scheme`, `bundle_id`, `[limits] max_usd = 5` |
| Everything else | Default: sweep on, wait 10 s, 25 steps |
| Launch arguments | None |

| Measured | |
| --- | --- |
| Plan | $0.03 |
| 11 driving calls | $0.08 |
| 6 screenshot batches | $0.30 |
| Total | $0.41 of a cap of $5 |
| Time | 24 minutes, build included |

**Verdicts:** 0 pass, 0 fail, 7 could not check. No wrong pass or fail.

| Criteria | Why they could not be checked |
| --- | --- |
| 4 | About code, tests or a particular random outcome: the planner said no tap can show them |
| 2 | Only a picture can settle them: the model's opinion was recorded, not a verdict |
| 1 | Leaned on the first screen's heading, and the app's first screen has none |

**Sweep:** 3 suspected findings of Medium level at the accessibility text size: text cut off twice, a tab bar over content
once. The Lead looked afterwards: the pictures show them. One was also on the open Duo.

**Missed:** a row label broken over three lines at the large text size was not reported.

| Unclear or weak | What happened |
| --- | --- |
| Ruled-out criteria | The driver still spent calls on the 4 the planner had ruled out |
| A second tab | A second tab of one screen was never opened, so part of a criterion was not looked at |
| States with one title | Screens are named by title only, so two states with one title show the same variant as checked and as not checked |
| Sweep views | 10 were not reached again, where the app's content is random or the hinge's move could not be confirmed |
| A ticket read alone | It can be out of date: the model flagged a value that a later ticket had changed on purpose |
| Random content | The app's own test launch arguments, set in `qa.toml`, would likely help. Not tried |

**Safety:** the app's own process opened no internet connection while watched. A system service does the StoreKit lookup,
which the watch does not see. No purchase or sign-in sheet was seen, no simulator or clone was left, and the app's folder
was unchanged.

The full report, settings and screenshots are kept outside the repository.

**What to fix next** (the user: improve it before another paid run; tickets 137 to 142):

- Do not drive for criteria the planner ruled out.
- Tell states with one title apart.
- Let a plan work where the first screen has no heading.
- Also: open every tab, use an app's fixed test data, find a broken label, know whether the hinge moved.

All six are built (Foundry 0.42.0 to 0.45.0), and tried on the sample app only. No paid run has been made since. A first
screen with no heading is known by all it shows, so one with changing content is "could not check".

## The second run on a real app

2026-12-30, the same ticket and commit, with the app's switch for a fixed shoe. One run, $0.71 of $5, 48 minutes.
0 pass, 0 fail, 7 could not check: the plan could judge none of the 7, so nothing could be saved.

| Better than the first run | Still poor |
| --- | --- |
| 99 views checked instead of 39; tabs and segments opened | The table screen was never checked on an open Duo (149) |
| Ruled-out criteria not driven | The betting screen counted nine times (150) |
| The same hand on every launch | A broken "18-21" was found by the model, not by the label check (151) |

The never-tap list did not match the app's own purchase button, and exploration tapped "Yes" to a priced offer of play
money. That is fixed apart from these tickets: QA refuses buttons that look like a purchase unless the project allows
them by name.

## The test library

Decided 2026-12-30. Tests are kept in Foundry, and a button also saves them into the project (tickets 144 to 148).

| Kind | What passing means | Saved from |
| --- | --- | --- |
| Criterion test | The criterion held | A run with a passed criterion |
| Screen test | The screen could be reached and showed its known elements | Any run; never counted as a criterion |

Only passed criteria without a step by position become criterion tests. iOS only: web QA has no replay yet, and that
is a later ticket. A replay costs nothing only where nothing needs a picture judged.

## Decisions

2026-12-26.

| Question | Decision | Whose |
| --- | --- | --- |
| A criterion only a picture can settle | "Could not check", with the screenshot. Nothing is passed by guesswork | The user |
| When QA runs | Any time you ask, and as a step in the build routines you choose | The user |
| An app that uses the network and declares no test setup | Ask first, naming the app, each time: QA's taps could change real data | The user |
| Repeatable tests | The replay file, with an XCUITest export (ticket 125). QA changes nothing in a project | The conductor |

## Not verified

- The model's parts beyond one run on the sample app and one on a real app: how often it plans or drives badly.
- Real projects beyond one ticket of one SwiftUI app, run once, where nothing passed or failed. UIKit, tab bars in a real app, web
  views, lists that scroll and system dialogs are still unverified.
- Two runs at once.
- AXe's claim to send nothing: a source search by name found no telemetry; no traffic was captured.
- AXe's behaviour on other Xcode versions.
- Web QA beyond the sample pages, and with a paid model. Chrome and the Browser pane.
- The XCUITest export on a project other than the sample app.
