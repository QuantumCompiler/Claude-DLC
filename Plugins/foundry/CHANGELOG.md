# Changelog

## 0.62.0

- The tester can be started and stopped from the app (Implement → QA → Try an app), with its step, problems and latest screenshot, and its results stay on that page. On your Mac only.
- The app's Tests page lists the tester's saved problems and can run them.
- A saved problem of an app that uses the network now asks for that yes, not the yes to build, which had asked again for ever.

## 0.61.0

- A problem the tester found can be saved as a test (`qa tests keep`) and replayed with no model. It answers still there, gone or could not check, and goes through the tester's guard.
- The tester's report numbers its problems.

## 0.60.0

- The tester no longer skips a button because it guesses it costs money, and it does the app's main thing first.
- `[taps] questions` in `qa.toml` lets a listed "Yes" answer one question for any amount.
- Keyboard keys are no longer listed as controls it did not try, and rechecks take one line of the report.

## 0.59.0

- The tester no longer refuses a button on a scrolling screen because of a price elsewhere on it, and a refusal says which element and rule matched.
- It goes on until what you asked is done, and the report lists the controls it saw and did not try.
- What only the element list shows, not the picture, is "Looks odd", never "Broken".
- The cursor can go into a plain field on a screen with a price (never one for paying or signing in, and Return is not pressed there).

## 0.58.0

- The tester can tap a game's play-money buttons when you list their whole labels under `[taps] allow` of `qa.toml`. It asks you with each label before the run, and the report says how often each was tapped. A purchase, real money and what the tester never taps stay refused.

## 0.57.0

- The tester does each problem's steps twice more from a new install. **Broken** and **Looks odd** are what was there both times; the rest is **Seen once**.
- The tester never cancels something you have (an order, a booking, a subscription) or closes an account; a plain "Cancel" that closes a sheet is still tapped.
- A run that is cut off leaves its report, written as things are found.

## 0.56.0

- The tester: "test my app" or "try signing up" through `/foundry:run qa`, with no ticket. One agent uses the app in a new iPhone simulator, light, dark and large text, and reports what is broken and what looks odd, with screenshots and steps. The agent's only tools are a guard's, which never buys, deletes, sends, shares, calls or signs out.
- The plugin now registers an MCP server of its own, `tester`.

## 0.55.4

- A QA finding for an element that cannot be seen or hit names it in words, no longer as JSON. Elements whose names differ only in a number are listed apart.

## 0.55.3

- The app no longer opens as a blank page after an install. The next time you load it, a server still running the old version shows "Starting the new version…" for a moment and restarts itself, at the same address.

## 0.55.2

- QA also reports a number, a range or a word of 2 or 3 letters that is broken across lines. A label that wraps between words is still not reported.

## 0.55.1

- QA counts screens that differ only in numbers as one screen, so a bet or a hand no longer fills the screen limit.
- A problem is listed once, with the screens it was seen on. Screens whose controls differ stay apart.

## 0.55.0

- QA checks a screen an open iPhone Duo shows beside another: it is known by its own title, not the other pane's heading, and what is found in each pane is listed under that pane's title.

## 0.54.2

- On an iPhone held on its side, the camera cutout no longer covers the menu.
- On a touch screen, Home no longer focuses the search box when it opens, and tapping a field does not zoom the page.
- The Reviews page fits a small iPhone.
- The Settings save bar shows only when there is something to save or to report.

## 0.54.1

- Text keeps its size on a phone held on its side and on the open iPhone Duo.
- On the phone, the Tests page shows each project's name without its folder path.

## 0.54.0

- `[tests] in_build = true` in `qa.toml` (off by default) makes the build's `foundry qa` step also run every saved test after a change (Orchestra does the run). A failed test goes back to the builder like a failed criterion.

## 0.53.0

- **Save to project** (on the Tests page) and `qa tests save <ticket>|all` write the saved tests into `qa-tests/` in the project (`[tests] folder` in `qa.toml`). Each file is shown first, nothing is committed, and a file that is not Foundry's is never written over.
- A clone lists and runs the project's tests. A project's file is data from outside, marked **from the project** until it has run. When yours and the project's differ, both are shown and you say which counts (`qa tests use`).
- A test that types into a field for a secret, or holds a value the app is built or launched with, is held back.

## 0.52.0

- A **Tests** tab under Implement: every project's saved tests, each ticket's criterion and screen tests with the saved commit, the last result, what was left out and why, the steps in plain words and the last screenshot.
- **Run** and **Run all** replay the tests (no model, no cost), one run at a time, asking first whatever `qa tests run` asks. **Remove** asks, and what is removed can be brought back.
- On a phone the page only looks, at both levels.

## 0.51.0

- A review names the changed files no reviewer read, each with the reason: in the report, on the review's page, in what `counsel.py` and the MCP tools print, and in the comment posted to a PR/MR (folded when long; past the forge's size limit the rest are counted). "No findings" then says it is about the files read.
- The hunter says why it gives a file to no reviewer (`left_out` in its plan). A file in neither list, or whose reviewers did not finish, counts as not read. No more files are given to reviewers than before.
- `counsel_review` with no `routine` uses the project's own routine when the project has a default among them or only one, and says which routine it used and why: for your branch, and for a PR/MR whose repository is the one in `folder`.
- `counsel_review` given a PR/MR number and your local copy in `folder` reviews it from that copy. Before, a number was refused for want of a link.
- An automatic review never approves when files were not read, whatever its policy says: it comments, and says why. A request for changes stays.
- The Reviews list and the finished review's notification say how many files were not read.

## 0.50.0

- A look-only phone is no longer shown controls that change something: installing, New review, Run again, Delete, deciding findings, generating a report, posting, the Inbox's buttons, and making or changing routines, skills and policies. Settings show their values as text. The Mac, and a phone set to **Look and change**, are as before.
- A page a look-only phone can't use says "Not available on your phone." in one line: Create, New review, New routine and QA runs, and in Orchestra's hub the Store and Automation.
- The phone's port (8378) goes to the newest running version: a newer server asks an older one to close its phone listener, and the older one goes on serving the rest. A server from before 0.50.0 cannot be asked and keeps the port until its session ends.

## 0.49.0

- `qa tests run all` runs every saved test on one build and one simulator. Each starts clean (the app reinstalled, the keychain and privacy answers reset) and has a time limit (`[limits] test_seconds`, default 180); one that hangs or breaks does not stop the others. Consent is asked once, before anything is built.
- One report for the set, `report.md` and `result.json`, says what broke since each test last passed.
- In a saved test, a button, field or screen that is not found by name is `could not check` with "test out of date?". A screen test now fails only when the app ends.
- The sample app's maker takes `--plant <folder>`: a break, a changed screen and a hang. The hang does not reach the time limit: its test comes out `could not check: another app came to the front` after about 45 s, as the blocked app is not kept in front.

## 0.48.0

- The saved QA tests of a project in one list: `qa tests` shows each ticket's criteria saved and left out, the commit and the last results; files saved by earlier versions are in it. `qa tests run <ticket>|all` runs them again with no model, `qa tests remove` asks first and moves them aside, and `qa tests back` returns to the version before the last good run or restores what was removed.
- Screen tests: a run also saves the way to each screen the sweep reached, and `qa tests run` walks them. They are listed apart, and passing means only that the screen could be reached and showed its known elements.

## 0.47.0

- QA never taps a buy button, in any path that taps: a criterion's steps, the way to a screen, the exploration, tabs and segments, `replay` (older files too), `export` and web pages. A button whose name says it buys, or carries a price, is left alone, and so is an agreeing button (Yes, OK, Continue, Confirm and the like) on a screen that names a price, a purchase or a subscription. `report.md` lists each as "not tried: looks like a purchase". A system purchase sheet ends the run as `could not check`. `[taps] allow` in `qa.toml` lets a named button through, and the report shows each allowance; no test file can carry one. The sample app has a `Shop` screen for it.

## 0.46.0

- The phone listener drops a connection that stays silent for 60 seconds (Ink 0.18.1's server code).

## 0.45.0

- QA knows whether the Duo hinge moved, or says why it cannot (ticket 142). Before the Duo variants, the sweep takes a screenshot closed and one open: their pixel sizes are the two displays. A variant is checked when its own screenshot has its posture's size (`display` in the result), so a screen is kept when the other posture was not reached or reads the same. It no longer compares the sizes of the two reads.
- QA keeps secrets out of its reports and exported tests (qa-small). `report.md` and the result name launch arguments without their values, and a failed launch says none. `qa export` writes no value of `qa.toml`: the test run gives them as `QA_ARG_<n>` and `QA_ENV_<name>`, and `needs` lists them. The web QA prompts say "web page", and the sample app has a tab bar, with `tabs-ticket.md` to reach it.

## 0.44.0

- QA finds a label broken across lines (ticket 140), as a suspected finding of kind `broken label`. It is told from the frames alone, so only a text of one word of 4 to 20 Latin letters is judged; a label of several words, a button's label and a heading are not.
- QA plans where the first screen has no heading (ticket 141). Such a screen is known by all it shows: exactly the same elements, with their values, and its buttons clear. Anything else is `could not check`, never a fail, and a screen with fewer than 3 different buttons and texts, or no button, is not taken. `qa export` leaves such a criterion out. The sample app has `qa-untitled.toml` for it.

## 0.43.0

- QA uses an app's own switch for fixed test data (ticket 139). Where `qa.toml` sets no launch argument or environment variable, the run skill looks in the project's code for such a switch, shows where it is and asks before writing it under `[launch]`; the runner sets nothing on its own. `report.md` and the result (`launch`) say which arguments were used, and the names of the environment variables, never their values. The sample app has a random part that `-fixed-data` fixes.
- Two review runs started in the same second can no longer get the same id.

## 0.42.1

- The copy of Ink is 0.18.0: it adds `ProjectName`, a project's name with its mark, which Foundry does not use yet, so nothing behaves differently.

## 0.42.0

- QA says first how many criteria it can check (ticket 137): on stderr after the plan, as `checkable` in the result and at the top of `report.md`. A criterion the plan has ruled out is no longer driven to or visited, so no model call or screen time goes on it, and its screen is no longer looked at for other findings unless another criterion leads there.
- The sweep opens tabs and segments and tells states apart (ticket 138). Each tab and segment of a screen it reached is opened, never one that looks like it buys, deletes, sends or signs out, and up to 12 states they lead to are revisited on every size, which takes more time and more screenshots for the model. Two states with one title are named apart, such as `Chart` and `Chart (Soft)`, and nothing is listed as both checked and not checked.

## 0.41.2

- The app's copy of Ink is 0.17.1: links in Markdown text (review comments, reports, skill text) can be read, and are underlined.

## 0.41.1

- The app's copy of Ink is 0.17.0: **nested bullets are drawn nested** instead of flat wherever the app renders Markdown, such as review comments, reports and skill text. In the Create chat, only a message with a code block shows the nesting.

## 0.41.0

- **QA can check web pages** (ticket 124). `qa.py web verify` (a written plan, no model) and `qa.py web run` (a ticket) serve a copy of a folder on 127.0.0.1 and try it in Playwright's headless browser, with an empty profile and nothing but that server reachable. The verdict rules are the app's. Playwright 1.66.1 is installed into Foundry's data folder only by `qa.py web install --yes`, after your yes.

## 0.40.1

- The app's copy of Ink is 0.16.0 (a `Segmented` option can take a color); the pages look as before.

## 0.40.0

- **A passed QA run can be exported as an XCUITest** (ticket 125). `/foundry:run qa export <ticket>` (`qa.py export`) writes the ticket's replay file as one Swift test file, with no model and no simulator, one test a saved criterion; what it leaves out is named in a comment with why. Where XCUITest cannot say what QA says, the test is stricter. It is written outside the project: adding it to the UI test target is a build's job. The proof on the sample app is `sample/qa/xcui/prove.py`.

## 0.39.0

- **Tabs are in alphabetical order, after Home**: in the side menu, the phone's tab bar, Orchestra's hub and the pages under Implement and Reviews. Each section still opens on the same page, and no address changes.

## 0.38.0

- **The app is at `/foundry`.** `/counsel-review` still works and leads there, so old bookmarks and links keep working; the browser's kept key, the query and the part after `#` come along.
- **The demo's QA run shows its evidence in words**, as a real run's does.

## 0.37.0

- **The QA page shows evidence in plain words**, for each criterion and each finding. Evidence of a kind the page does not know is shown exactly as written, and `result.json` and `report.md` are unchanged.
- **A run's page shows the short commit id**, as the list of runs does.

## 0.36.0

- **A yes to QA covers every working copy of the same repository on this Mac**, so a new worktree does not ask again. Another repository still asks, and so do a clone elsewhere, a submodule and a `.git` that only points at an approved repository. A yes given before stays good for its one folder. The network question and the cost cap are unchanged.

## 0.35.0

- **The app has a QA page under Implement** that shows the runs: each criterion's verdict with what was observed, the steps and the screenshot, the findings, and what was not checked. It is read only.

## 0.34.0

- **The page server serves QA runs**, read only: the list of runs, one run with its criteria and findings, and its screenshots, for an app page that comes later. A damaged run is listed as damaged, and a request can reach no file outside its run's folder. A run now records the project folder's name. The demo seed adds three made-up QA runs.

## 0.33.0

- **The QA sweep reports what it finds** on each size and appearance: missing labels, overlapping buttons, text to a tester and a crash on the way, and, from a model that now looks at its screenshots within the run's cap, text that is cut off or unreadable, listed as suspected. A finding seen in several is listed once, with where it was seen. Buttons that do nothing and dead ends are not tried on the other sizes; a screenshot no model looked at is said not to have been checked for cut off or unreadable text. One screen of each name is revisited before more states of the same one. The sample ticket has a thirteenth criterion that takes a run to the screen with the planted closed-Duo overlap.

## 0.32.1

- **The QA sweep works on an iPhone Duo**, where every size was "not checked". Open, a Duo gives the app's frame turned sideways; the screen is now read from the group under it that has the screenshot's shape. A screen whose title comes back as plain text after a hinge move or an appearance change is taken as the same screen, when the title is the highest text, no new heading is there and the rest agrees.

## 0.32.0

- **A QA run revisits the screens it reached** on iPhone light, dark and at an accessibility text size, and on iPhone Duo closed and open, light and dark, in simulators of its own. It keeps the elements and a screenshot of each, with no model call; findings from them come later. What could not be shown is listed as not checked, with the reason. `sweep = false` in `qa.toml` turns it off.

## 0.31.0

- **`/foundry:run qa replay <ticket>`** does the saved steps and observations of a ticket again with no model call, with the same consent, guards, own simulator and cleanup as a run. A missing, damaged or changed file, another version, other criteria or another app is an error. What the file left out is could not check, so such a replay does not pass. It changes neither the project nor the replay file.

## 0.30.0

- **A good QA run saves a replay file** of its ticket in Foundry's data folder: the steps and expected observations of each criterion that passed, never a step by position. A good run went to its end with no failed criterion and at least one to save; any other run leaves the earlier file. The report says what was saved and left out. Replaying it comes later.

## 0.29.1

- **A free rehearsal of a QA run** on the sample app: set `FOUNDRY_QA_CLAUDE_BIN` to the full path of `sample/qa/stand_in.py` and `qa.py run` with `sample/qa/run-ticket.md` costs nothing. The stand-in knows that ticket only and does not look at pictures.

## 0.29.0

- **`/foundry:run qa <ticket>`** tests a ticket's acceptance criteria in the iOS app: a model writes what must be seen before the app runs and drives to the screen from a closed list of steps, plain code decides. It lists what else it finds, stops at `max_usd` (default 5) and writes a report. It asks before first building a project, and each time for an app that uses the network and declares no test setup.

## 0.28.0

- **QA verdicts** (`scripts/qa.py verify`): plain code judges each criterion of a plan file as pass, fail or could not check, from what it reads in the simulator. A sample app with planted bugs is in `sample/qa/`. No command or model yet.

## 0.27.0

- **QA runner** (`scripts/qa.py`): builds an iOS app from a commit, launches it in a simulator of its own, drives it with your installed AXe, and removes both afterwards, also after a stop or a kill. No command or model yet: `/foundry:run qa` comes later.

## 0.26.1

- Foundry declares the activity words for its jobs in `persona.json`.

## 0.26.0

- The app no longer keeps its key in a cookie. A link from `/foundry:info open` works once and the page keeps the key itself; the old cookie is removed and the key is changed once on the first start. Run `/foundry:info open` once in each browser you use.
- Phones sign in again once.

## 0.25.5

- **Agents name a model family, not a version**; Settings names each choice from the model Orchestra approved.
- Needs Orchestra 0.81.0, which applies the approved model of each family. With Orchestra off, its agents run Claude Code's own latest model of their family.

## 0.25.4

- **Security: reviews that run on their own are confined.** They read the repository under review, what you attached and the skills, and no longer use your Claude Code settings. An automatic post that names a file outside the repository is held for you.
- **Security: the app's server is checked before it is trusted.** After updating, a server still running from the older version keeps the usual address until it stops; the new one uses another port meanwhile.

## 0.25.3

- **Model choices are named by one rule**, so Settings shows Opus 5.6 and Sonnet 5.6 for the aliases.
- **A chart's total no longer covers a very small column** (Ink 0.15.0).

## 0.25.2

- **Sonnet 5.6.** The draft, implement and step-up reader agents and the `review` pack's default model are `claude-sonnet-5-6`.

## 0.25.1

- **Always-loaded text is under the 600-token budget.** Skill descriptions are shorter, and the 8 playbook agents say
  "Playbook stage; never call directly." (983 to 596 tokens by `check_context_budget.py`). `review`, `run` and `create`
  keep the trigger words people type (review my branch, PR, MR, implement, port, /counsel-review). Nothing was renamed or removed.

## 0.25.0

- **The gate review and the automatic review's report writer pass `--strict-mcp-config`.** No connector's tool schemas (about 25-29k
  tokens) load into these headless `claude -p` runs any more. Tests cover both argvs.

## 0.24.0

- **The old `foundry:build` skill is gone.** Say `foundry:implement`. A routine's `pack = "foundry:build"` still works.

## 0.23.0

- **A project's own review routines and skills.** Foundry reads `<project>/.claude/foundry/routines/*.toml` and
  `skills/*.md`, as well as yours and the store's; when a name is in more than one, the project's wins, then yours. It
  is the repository a review runs on (or, for the app, the folder it was opened in). Routines & Skills and
  `/foundry:info routines` say where each one comes from (`project`, `yours`, `store`). A project's own are read only
  in the app: change the file in the project.

## 0.22.0

- **“Select every review shown” selects what is shown.** On the Reviews list it no longer reaches into a closed
  “Previous reviews”: the selection, the “N of M selected” text and the count cover the rows you can see, and closing
  the section drops its reviews from the selection and cancels a pending delete. Needs Ink 0.10.0, whose
  `CollapsibleSection` reports `onOpenChange`.

## 0.21.1

- **The demo seed needs `--seed`.** `sample/seed.py` ignored its arguments, so `seed.py --help` reseeded the real data
  folder. It now uses `argparse`: only `--seed` seeds, `--data <folder>` seeds a folder instead of
  `CLAUDE_PLUGIN_DATA` or the usual one, and with no arguments or `--help` it prints its help (naming the folder it
  would use) and writes nothing. The tests pass `--seed` with a temporary data folder, and a new test checks that
  neither no arguments nor `--help` writes anything.

## 0.23.0

- **Recent and previous runs.** The Implementations list uses Ink’s `RunsList`: repeats folded, “Recent runs” (started
  today or running) and “Previous runs” as collapsible sections that remember their state, and “Previous runs” always
  starts closed. Home gets a “Recent implementations” section with the same list. The Reviews list keeps the reviews
  started today in plain rows and puts the older ones under a collapsible “Previous reviews” (closed by default, open
  while a search has hits in it); selecting, counts and delete cover both.

## 0.20.0

- **Implementations and Reviews.** The two sides carry the names the user uses: **Implementations** (formerly Build:
  New implementation, Implementation runs, Implementation routines & skills, Default implementation routine, the
  implementation skills and rules files) and **Reviews** (formerly "Counsel Review"). Home, search, the Library, the
  Create chat, the Store, Projects, the phone note and the commands the app sends (`/foundry:run implement …`) follow.
  Elsewhere "Counsel Review" now reads "Foundry". The app's server answers `/api/implementations`,
  `/api/implementation`, `/api/implementation/start` and `/api/implementation/default` as well as the old
  `/api/build*` paths, and Create's kinds are `implementation-routine` and `implementation-skill` (the old ids are
  still answered). Names that stay because other things depend on them: the `counsel-review` data and store folder,
  the MCP server name and cookies, and `counsel.py`.

## 0.19.6

- **`/foundry:implement`.** The engineering side's command is `/foundry:implement` (`/foundry:build` and `build` in
  `/foundry:run` still work for two releases); its agents are `foundry:implement`, `-strong` and `-review`, its pack
  `packs/implement.json` (the job `build` is still read) and its prompts `prompts/implement/`. `counsel.py
  implementation-default` replaces `build-default`, which stays an alias. Needs Orchestra 0.22.0. The app's labels
  follow in the next release.

## 0.19.5

- **Home tiles on Ink's `LinkCard`.** The tiles on Home now use Ink's shared `LinkCard`, so they get a focus ring when
  reached by keyboard.

## 0.19.4

- **Shared server code.** The page server and the phone's sign-in now stand on Ink's `ink_server`, carried in
  `vendor/ink-server/`. Nothing behaves differently.

## 0.19.3

- A project's own default build routine is used, shown and marked on Routines & Rules.
- A project picked in the hub is read from its main checkout, not from whichever worktree ran the last build.

## 0.19.2

- Choosing another project's routine as the default build routine, from All projects, showed "there is no build
  routine named … here". It is checked where the routine lives.
- With several projects' files listed, each project's are under its name.
- A default this project doesn't have is said in a line, not left to look like a fault.

## 0.19.1

- A build's fixer is told to keep every stated requirement, and its reviewer to verify stated limits.
- A run whose last fix was not reviewed shows as unreviewed.

## 0.19.0

- The app's navigation is six entries: Home, Implement, Reviews, Create, Store, Settings. Implement holds the build
  runs and Routines & Rules; Reviews holds reviews, Automation and Routines & Skills; Projects is under Settings.
- Old addresses (`#/builds`, `#/library`, `#/routines`, `#/automation`, `#/projects`) redirect.
- On a phone the tab bar has all six.

## 0.18.1

Found by a real build started from New build.

- In a narrow window (the desktop app's browser pane) the navigation filled the first screen and pushed the page
  below it. It now runs in rows above the page.
- Opening or reloading a page's own address jumped to wherever the session had last sent the app.

## 0.18.0

Build and review are kept apart. Needs Orchestra 0.18.0.

- **Routines & Skills** has a Build / Review switch: build routines, build skills and rules files on one side, review
  routines and review skills on the other, each with its own search. The Store has the same switch, and Create lists
  its kinds under Build, Counsel Review and The app.
- **A default build routine**, beside the default review routine. New build starts on it, and so does a build asked
  for with no routine or rules file.
- With All projects picked, the build side shows every project's build files.

## 0.17.1

- With Orchestra installed, the Foundry button above the prompt gives way to the Orchestra button.

## 0.17.0

Foundry's app is both sides, building and reviewing. Needs Orchestra 0.17.0.

- **Home** is titled Foundry, shows what is running across builds, ports and reviews, and has **New build** beside
  **New review**.
- **Build** pages: Build runs (each run's report, checks, reviews and change), New build, and Routines & Rules (build
  routines, build skills and rules files). The navigation has Build, Counsel Review and shared pages; Projects counts
  builds too.
- **New build** hands `/foundry:run build …` to the Claude Code session behind the app, or shows it to run when none
  is listening. It can't be started from the phone.
- **Create** makes build routines, build skills and rules files, saved to your own Orchestra folders.

## 0.16.4

- Says how it is previewed, for the servers list Orchestra writes.

## 0.16.3

- A clone of a repository on this computer (of a worktree, say) is that repository's project. Temporary folders and
  plugins' data folders are no longer written to your own hub as projects.

## 0.16.2

- **Filter by repository lists each repository once.** It grouped by folder, so every review of a PR in a fresh clone
  showed as another repository; it now groups by project (the git remote first), older reviews included.
- The button above the prompt and the app's Settings card are called Foundry.

## 0.16.1

- **The app is called Foundry**: its header, page titles and its entry in the hub. The review side keeps the name
  Counsel Review.

## 0.16.0

- **Digest is here**: its reader agents (`foundry:digest`, `foundry:digest-deep`) and skill moved from Orchestra, whose
  hooks still keep the answer cache and route the calls. Needs Orchestra 0.15.0.

## 0.15.0

- **Counsel Review is now part of Foundry** (`foundry`, marketplace `foundry-local`, folder `Plugins/foundry`). The
  review side keeps the name Counsel Review. Commands: `/foundry:run` (build or review), `/foundry:create` (skills,
  routines, settings, the Store, the look) and `/foundry:info` (addresses, `routines`, `open`).
- **Data moves on first use**: `counsel-review-counsel-review-local` is copied once into `foundry-foundry-local`, after
  any running review ends; the old folder is left as it was. Saved paths and the hub's project entries follow.
- **Old names for two releases**: `/counsel-review`, `/cr` and `/counsel-review:…` run the new commands and say so.
  `mcp_server.py` and `cli.py` at the old path start Foundry's, so an MCP registration or a PATH link keeps working.
  The MCP server and tool names, `counsel.py`, the `counsel-*` agents, `COUNSEL_*` and `Store/counsel-review` keep
  their names.
- **Builds and ports** arrive from Orchestra (0.14.0): their agents (`foundry:inventory`, `build`, `build-strong`,
  `build-review`, `draft`, `draft-strong`, `review`), prompt templates and packs. The prompts read as before.
- Needs Orchestra 0.14.0.

## 0.14.0

- The app opens inside Orchestra's hub (Orchestra 0.13.1 or later), under **Counsel Review** in its side bar. A server
  says where it is in `~/.claude/hub/counsel-review.json` (your user only); one the hub starts stops after ten minutes
  without a request, checks no inbox and runs no automatic reviews.
- A **Project** picker and a **Projects** view: one project's reviews, or all of them. Older reviews get their project
  the first time they are listed. Home, Reviews and search follow the picker.

## 0.13.3

- Ink 0.4.1: inside the Orchestra hub the app draws its page alone and follows the hub's theme.
- Create's list of kinds is asked for by a relative address, so it works under the hub.

## 0.13.2

- Docs: from Orchestra 0.13.0 a build's review gate runs the `review` job pack. `counsel.py gate` stays, unchanged,
  for older Orchestra and for other scripts.

## 0.13.1

- Security: a `--preview` server, which needs no token link, refuses to start reviews. Since 0.12.0 it could.

## 0.13.0

- Create makes or changes anything in the plugin from one chat: a review skill, a routine, an automation policy
  (saved switched off and in draft mode, by the page's own Save), a settings change or the app's look
  (`<data>/ui/custom.css`, which the app now links). What it can make is a list in `counsel_core/kinds.py`; build
  routines, build skills and rules files are listed there as still to come.

## 0.12.0

- Reviews run on Orchestra's job-pack engine: from the command and skill, the app, automatic reviews and the MCP
  server. Orchestra 0.12.5 or later is now required and comes in as a dependency; with it off, a new review says
  what to turn on. Writing comments for a report, and `counsel.py gate`, run as before.
- The app starts a review itself, without a turn in your conversation.
- A review that runs without a session (automatic, MCP, or from a terminal's server) gives reviewers set to
  `inherit` Sonnet 5.5, not your default model, and needs `claude auth login`.
- An automatic review where a reviewer failed posts nothing. One that Orchestra was not ready for is tried again.
- Security: in a review, the reviewers' git reaches only the folders they may read, and no repository around them.

## 0.11.1

- `page_server.py --preview PORT` for a one-click preview entry: the page needs no token link, so anything on this
  computer can use the app while it runs. Sessions' servers are unchanged.

## 0.11.0

- A `review` job pack (`persona.json`, `packs/review.json`, `scripts/pack.py`) lets Orchestra's engine run a
  review: Orchestra 0.12.2 or later, `orchestra.py pack-start --pack counsel-review:review`. Nothing uses it yet:
  the command, the app and automatic reviews work as before, and Orchestra is not required.

## 0.10.3

- Security: the reviewers' git refuses paths outside the repository, which `git diff` would have read.

## 0.10.2

- Security: reviewers no longer get `git *`. A prompt injected by the code under review could have used it to run
  any command. They read git through `counsel.py git`, which allows only reading subcommands.
- Security: a review that runs on its own (automatic, gate or MCP) can no longer post, or change settings,
  policies, routines or skills, through `counsel.py`.

## 0.10.1

- Internal: the project of a PR/MR link comes from the shared module's `from_remote`. No change in behaviour.

## 0.10.0

- Each review records which project it belongs to (the repository reviewed, never the temporary checkout), and the
  plugin writes the number of reviews per project to `~/.claude/hub`. Counts only: no code and no findings.

## 0.9.2

- The app calls its API by relative addresses, so it also works when served under another path.

## 0.9.1

- The button above the prompt shares one row with other Claude-DLC plugins' buttons, through the shared
  `buttonRow` file. Orchestra no longer has to place it.

## 0.9.0

- The web app moves to React 19 and TypeScript on Ink 0.1.0, the house design system. Its source is in `app/` and the built app is committed in `app/dist/`, so installing the plugin still needs only Python. The views, the data and the behaviour are the same as before; the old single page is gone.
- A stricter security policy: the page runs no inline script, only its own files from `/assets/`.
- A tab bar on phones, in place of the side menu.
- A theme choice in the footer: System, Light or Dark.
- The name people read is now "Counsel Review": on the button above the prompt, in the command's replies, in the app, and in the headings and footers of reports and posted comments. The plugin id, the commands (`/counsel-review`, `/counsel-review:*`, `counsel-review start`), the MCP server name and the folders keep their names.
- New Ink components, added to Ink for this app: the tab bar, the segmented control, the QR code, the dialog, the diff and the markdown view among them.
