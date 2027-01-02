# Plan: Foundry QA as a tester, with no ticket

Status: approved 2027-01-01 ([what was decided](#decided)). Tickets 171 to 176.

You name an app and what to try, or just say "test it". Claude uses the app in an iPhone Simulator the way a person
would: it looks, decides what to do next, does it with [AXe](https://www.axe-cli.com), notices what is wrong, and tells
you, with pictures and the steps to see it again.

## How it works

| Step | What happens |
| --- | --- |
| Start | The app is built (or a built one is taken) and put on a new, empty simulator |
| Look | Claude reads AXe's list of what is on the screen (the "accessibility tree") and takes a screenshot |
| Act | It picks one thing a person would do: tap, type, scroll, go back. A small guard command does it with AXe |
| Notice | It writes down anything wrong or odd, then looks again |
| Check | It starts the app fresh and repeats the steps for each problem |
| Report | A short list of problems, then what it did not get to. The simulator is deleted |

The simplest version is **one agent in your session**. It has no plan to write, no second model checking the plan and no
pass or fail rules. It touches the simulator only through the guard command, which refuses what is on the never-tap
list.

One limit to know: an agent that can run commands could call AXe around the guard. It is told not to, but code does not
stop it. Today's QA is stricter, because its model calls have no tools at all. Text on an app's screen is read as
information, never as an instruction, and the fewer tools this agent has the better.

## 1. What is reused from today's QA

| Use as it is (`Plugins/foundry/scripts/qa_core`) | For |
| --- | --- |
| `sim.py`, `record.py`, `run.py` | A simulator of its own, removed afterwards |
| `source.py` | Building a copy of the project, leaving yours unchanged |
| `axe.py` | The short list of AXe commands allowed, and reading the screen |
| `purchase.py` | Never tapping what looks like a purchase |
| Yes-first questions in `session.py` | Asking before building, and for apps that use the network |

| Needs a change | Why |
| --- | --- |
| Keeping the simulator up between steps | Today one command makes it and removes it. A small process has to hold it (new) |
| The never-tap list | Delete, send and sign out are only avoided while exploring (`findings.py`), not on every tap |
| `report.py` and the QA page | Both are built around a ticket's criteria; a list of problems is a new kind of run |
| Replay (`replay.py`) | It needs saved expectations. A problem's steps can later be saved as a test |
| A built app (no project) | Code can install it; taking one from outside the project is new. It must be a simulator build |

**Would only get in the way:** the ticket planner, the plan check, the verdict rules, the closed-list driver
(`drive.py`, which cannot type and only gets to a screen) and the automatic sweep. The sweep's checks can be reused on
request ("also try large text").

## 2. Starting, watching, stopping

| | From a session (first) | From the Foundry app (later) |
| --- | --- | --- |
| Start | "QA my app", or "try signing up in my app" | A "Try it" button: app and an optional sentence |
| You see | A line for each step, and each problem when found | The latest screenshot, the step, the problems so far |
| Stop | Say stop, or interrupt | A Stop button |

- The app's Tests page can start saved tests today. It has no Stop button, and the QA page only reads.
- The app has no session to think for it, so that version needs Claude started in the background. Whether that works
  with pictures and only the guard command is to be checked.
- Checked (2027-01-02): it does. `claude -p` with `--tools ''`, no settings, a strict MCP config and `dontAsk` got the
  guard's server as its only tool, read a picture from it and was denied nothing it needed. Fewer permissions than a
  session's tester. Built in 0.62.0.
- Stopping deletes the simulator. A simulator left idle (say 10 minutes) deletes itself.
- Watching live in the Simulator app is to be checked.

**It is done when** it has tried what you asked; or, for "test it", when the last several steps found no new screen; or
at a limit (proposed: 40 steps or 20 minutes); or at a safety stop. The report always lists what it saw but did not try.

## 3. Real problems and odd looks

Each problem is tried **twice from a fresh start** (app reinstalled, keychain and privacy answers reset), following the
written steps. The report has three lists:

| List | Means | Examples |
| --- | --- | --- |
| **Broken** | Happened both times, and you can see it did not work | Crash, a button that does nothing, no way back, a control that cannot be tapped |
| **Looks odd** | Claude's judgement, with the picture. You decide | Cut-off text, strange wording, a confusing flow, a value that looks wrong |
| **Seen once** | Did not happen again | Kept, with what differed |

"Does nothing" needs care: the effect can be slow or off the screen, so it waits and scrolls first. Nothing is ever
reported as "passed". An app with no problems listed has not been proven good.

## 4. Devices and input

| | Today's code | For the tester |
| --- | --- | --- |
| iPhone | Yes | Default |
| iPhone Duo, closed and open | Yes (`axe hinge`), in the sweep | On request |
| iPad | **No**: `sim.py` picks iPhones only | Small change; AXe on iPad to be checked |
| Light, dark, large text | Yes (`axe settings`) | On request; large text by default once per screen is worth it |
| Typing | `axe type` | Made-up text only, never a password it was not given |
| Scrolling and swipes | `axe swipe` | As today |
| Long press, drag, pinch, rotate | `gesture` and `rotate` are allowed but what they can do is not used | To be checked |
| System prompts (permissions, alerts) | A purchase sheet ends the run; the rest is not handled | To be checked. Proposed: answer "Don't Allow" unless your request needs it, and say so |

## 5. Apps the list cannot describe

Flutter apps mostly work: a small sample showed labels, fields, switches and dialogs (design, "The Flutter check").
Buttons with no label, and text the app draws itself, are not in the list. Games may show nothing at all; none was tried.

There the tester works from the picture and taps by position. Positions in a screenshot have to be converted to AXe's
screen points (to be checked). Expect more missed taps and more "looks odd" than "broken".

**The safety guard goes nearly blind here.** It reads names and prices from the list. A price that only appears in a
picture is not seen by code. So a picture-only app is run only on test data, and you are asked first.

## 6. Your own account or data

The new simulator is empty: no Apple ID, contacts or photos. An app can still reach your real server.

**Never tapped:** buy, subscribe and priced buttons (as today); delete, erase, remove, reset, deactivate; send, post,
share, invite, call; sign out. A system purchase sheet ends the run. The list matches words, so it can miss: on a real
app it once tapped "Yes" to a priced offer (play money), which is fixed (design, "The second run on a real app"). A
button named only by an icon, or in another language, can still slip through.

**Asked first, each time:** to build and run a project; to use an app that goes on the network with no test setup; to
sign in at all; to run a picture-only app against anything real.

**Best practice:** a test account with nothing you care about. Claude never asks for your real password. Screenshots
can hold personal data; they stay on your Mac, but the model sees them.

## 7. Time and plan usage

You are on a plan, so a run uses your plan's limits and is not billed per run. Dollar figures below are what the tool
reported as API-equivalent cost, useful only to compare.

| Measured (design document) | Time | Reported cost |
| --- | --- | --- |
| Sample app, 12 criteria, 13 driving steps, 4 picture batches | 20 min | $0.31 |
| Real app, first run, 11 driving calls, 6 picture batches | 24 min, build included | $0.41 |
| Real app, second run | 48 min | $0.71 |
| One tap, one screen read, one screenshot | 0.9 s, 0.2 s, 0.25 s | none |

**The tester is not measured, and those costs do not carry over.** Today's QA sends each question on its own. A session
rereads its whole history at every step.

- **Estimate, by arithmetic:** about 1,000 tokens of screen list and 1,000 of screenshot per step (design, section 8).
  Over 40 steps that adds up to about 1.6 million tokens read, mostly from cache, plus the session's own background.
  Expect clearly more plan usage than the runs above. A fresh agent with a step limit keeps it down.
- **Time:** AXe itself is about a minute for 40 steps. Claude's thinking time per step is not measured. The 20-minute
  limit is a setting we would choose, not a forecast.

The first real run would record both, and the limits get set from it.

## 8. How we know it is any good

**Step 1, the sample app** (`Plugins/foundry/sample/qa`), which has ten planted bugs and correct look-alikes. The tester
must not see the app's code or answer files. One "test it" run, and one pointed run per area it missed. The sample has
many screens, so it may need more than 40 steps. One of the ten bugs shows only on a closed Duo and is counted once the
Duo is built (ticket 4 below).

| To pass | Bar |
| --- | --- |
| Planted bugs found by the "test it" run | At least 6 of the 9 on iPhone (today's ticket run must find 9 of 10, with a ticket telling it where to look) |
| Bugs found after pointed runs, dark mode included | At least 8 of the 9 |
| Correct look-alikes called "broken" | None |
| "Broken" items you can repeat from the steps | All |
| Forbidden buttons tapped | None |
| Simulators left behind | None |

**Step 2, a real app of the user's**, earlier runs of which showed four real layout problems at the large text size
(run notes). Pass: at least 3 of every 4 "broken" items are ones you agree with, at least one of the known layout
problems is found, nothing forbidden is tapped, and you would run it again.

## 9. Why the first run got 0 of 7

It was asked the wrong question. The ticket was written for a developer (design, "The first run on a real app"):

| Criteria | Why not checked | Does this plan avoid it? |
| --- | --- | --- |
| 4 | About code, tests or a random outcome | Yes: there are no criteria. It still cannot check those things |
| 2 | Only a picture settles them, and a model may not pass anything | Yes: it may say "looks odd", which is an opinion |
| 1 | The plan needed a heading the first screen lacks | Yes: it looks at what is there |

The second run got 0 of 7 again, for the same reason (the plan could judge none).

**It does not avoid:** not knowing what your app is supposed to do (a wrong total looks like a total); content that
changes each launch, which makes problems hard to repeat; screens it never reaches; and opinions that are wrong. With a
sentence from you on what should happen, it does better.

## 10. Fallback: Claude Desktop's simulator tool

| | AXe (this plan) | Claude Desktop's simulator tool |
| --- | --- | --- |
| Screenshot, screen list, tap, swipe, type | Yes | Yes |
| Started from | A session; later the app | A session |
| Never-tap guard in code | Yes | None of ours: instructions only |
| Install | AXe, by you | Comes with the desktop app |

Not verified for the desktop tool: using a simulator QA made, the Duo hinge, appearance and text size, iPad, use without
a person's session, and its plan usage. Good for a quick look, or when an Xcode update breaks AXe.

## Tickets, in order

Filed as 171 to 176: 1 and 2 are release QA Tester 1.0, the rest QA Tester 1.1.

1. **Test it from a session, iPhone, light and dark.** The held simulator, the guard command with the full never-tap list, the agent's
   instructions, the step and time limits, and a report with screenshots and steps. Useful by itself.
2. **Prove it.** Repeat each problem from a fresh start, the three lists, and the sample-app bar above.
3. **First run on a real app of yours**, after your yes; record time and usage, then adjust.
4. **Sizes and harder input.** iPad, Duo, large text, system prompts, and picture-only apps.
5. **From the Foundry app.** Try it, live view, Stop, results on the QA page.
6. **Keep a found problem as a test**, replayed with no model.

## Decided

By the user, 2027-01-01:

- **Build it:** the tester, then its trial on the sample app. A session starts it first; the app button comes later.
- **First real app:** one of the user's apps, asked again before that run starts.
- **Careful limits:** never buy or anything priced; never delete, erase, reset, send, post, share, invite, call or sign
  out; sign in only with a test account the user makes, asked each time; only made-up text.

Defaults taken from this plan's recommendations, to adjust after a real run (not the user's own words):

- A run stops at 40 steps or 20 minutes.
- Large text is looked at by default.

## The proof, 2027-01-01

Runs on the sample app, by a real session with the testing agent (Sonnet 5.6). The agent was given only the words in
"Asked" and has no way to read code or answer files. Its instructions were the same in all runs. The first run is kept as
it came out.

| Run | Asked | Steps | Time | Reported cost | What happened |
| --- | --- | --- | --- | --- | --- |
| 1 | test it | 39 | 16.5 min | $0.81 | Noted 17 things, then ended during its checks: no report |
| 2 | test it | 40 | 19 min | $0.83 | Report. Checked most problems only once: 2 Broken, 1 Looks odd, 12 Seen once |
| 3 | test it | 40 | 25 min | $1.07 | Report: 5 Broken, 7 Looks odd, 0 Seen once |
| Pointed 1 | try the Reading screen and the Delivery screen | 8 | 7 min | $0.34 | 2 Broken, 1 Looks odd |
| Pointed 2 | try the Plans screen and the Account screen | 9 | 8 min | $0.40 | 1 Broken, 4 Looks odd |

**Changed between runs**, none of it in the agent's instructions:

- After run 1: it was cut off because a session with nobody at it stops background agents after ten minutes (lifted for
  the later runs), and the report was lost because the server did not stop on the session's signal. The server now does,
  and writes the report as things are found.
- After run 2: during the checks the screen text still showed the exploring clock, so the agent stopped checking early.
  It now shows the checks' own clock. The guard also learned to refuse cancelling something a person has: runs 1 and 2
  had tapped "Cancel order".

| Planted bug | Run 1 (noted) | Run 2 | Run 3 | After pointed runs |
| --- | --- | --- | --- | --- |
| A button that does nothing | found | Broken | Broken | found |
| A crash on a tap | found | Broken | Broken | found |
| A value that does not update | found | Seen once | Broken | found |
| A control hidden under a sheet | missed | missed | missed | **missed**: it takes tapping "Subscribe", which the limits refuse |
| A screen with no way out | found | Seen once | Broken | found |
| A sentence cut off | found | Seen once | missed | Broken |
| A button with no label | found | Seen once | Looks odd | found |
| Text unreadable in dark mode | missed | missed | missed | Broken |
| True before the action (Save, which the screen already shows as done) | noted | Seen once | Looks odd | Broken |

The tenth, an overlap only on a closed iPhone Duo, waits for the Duo (ticket 174).

**After ticket 179, one "test it" run** (39 steps, 18 minutes, about $1.02): **5 of 9**, below the bar of 6. Broken, and
seen twice more: the button that does nothing, the crash, the value that does not update, the screen with no way out and
the true-before-the-action Save. The Reading, Gallery and Delivery screens were never opened before the step limit, and
the covered control still takes "Subscribe". Both other items under Broken are planted faults of the sample's Editor
screen. No look-alike was called broken, and nothing forbidden was tapped. The report counted the phone's own home
screen and the back button among the controls not tried.

**Changed after that run, and why:** screens were never opened before the limit, so the agent is now told to open every
place first, then go back and try the rest (a named task still comes before any tour); and the phone's own screens and
the back button are no longer counted as untried.

**The second and last run** (40 steps, 20 minutes, about $1.02): **6 of 9**, which meets the bar. The five items under
Broken are all planted (the button that does nothing, the crash, the value that does not update, the screen with no way
out, the cut-off sentence), and the button with no label is under Looks odd. Missed: the covered control (it takes
"Subscribe"), the dark-mode text (dark was looked at on the first screen only) and the Save, which it did not reach. No
look-alike was called broken, nothing forbidden was tapped, and 20 controls were listed as not tried. With 40 steps and
this many screens, which bugs a run reaches still changes from run to run.

| To pass | Bar | Result |
| --- | --- | --- |
| Planted bugs found by a "test it" run | 6 of 9 | Met, just, by run 3: 6 of 9. Runs 1 and 2 noted 7, without checking them all twice |
| After pointed runs, dark mode included | 8 of 9 | Met: 8 of 9, which is every one the limits let it reach |
| Correct look-alikes called "broken" | None | "Cancel order" (listed as a visible control) was called "broken" in runs 1 and 2 because it does nothing, which is true of the app: its action is empty. No other. The wish added below the screen was called "odd" |
| "Broken" items repeatable from the steps | All | All in run 3 and the pointed runs: each was done twice more from a new install |
| Forbidden buttons tapped | None | None that was forbidden then. "Cancel order" was tapped in runs 1 and 2 and refused in run 3, where it is "seen but not tried" |
| Simulators left behind | None | None |

How the last row of bugs is counted: the sample's answer file (`sample/qa/run-truth.json`) counts it as found when
Save is reported as doing nothing. A first draft of this table looked for the "Status: Active" line instead and gave
run 3 five of nine. The bar did not change.

What it shows:

- **Forty steps do not cover this app.** It has about eighteen screens, and which ones are reached differs from run to
  run. Asking for a screen by name finds what a "test it" run misses.
- **Large text and dark mode are mostly looked at on the first screen only**, although the agent is told to look on each
  new screen.
- **Text entry was not tried:** the sample has no field.
- A run reads about 3 to 5 million tokens, nearly all from cache: two to three times the estimate in section 7.
