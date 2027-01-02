# Changelog

All notable changes to this project are documented in this file.

## [Unreleased]

### Added

- **A command that asks is answered — the input of the shell is the operator's**
  (#177).  The operator typed `sudo apt remove jq` in the shell mode and the
  tool answered his line for him: the command was started with its input
  closed, so `apt` asked `Do you want to continue? [Y/n]`, read the end of the
  file, took *no* whatever the default of the marker is, and wrote `Abort.` —
  the prompt and the refusal of a tool reading like a refusal of the operator's
  own line.  The input of a command is a **pipe** now, and the line the
  operator types while the command waits is written into it: `› y` stands in
  the transcript under the question, and the command carries on.  Nothing is
  added to the answer — the shell does not take the default of a prompt and
  does not append a yes — and an empty line is the line break the operator
  gave, with the default of the tool left the tool's own rule.  The question
  that waits is read from the line the command has **not ended**
  (`ShellState.awaiting_answer`), and not from the lines behind it: a tool that
  waits writes its question and stops on it without a line break, and the ended
  lines of a command that *was* answered carry the question it answered —
  reading those would take an answered question for one still waiting, and the
  line the operator meant as a command for an answer.  The markers are the
  narrow ones of `core/shell/question.py`.  A command that asked nothing is
  given nothing: the line is still refused and stays in the bar, and `\exit`
  is still the way out of a command that waits, because a tool must not read
  the operator's way out as its "no".  The pipe is closed the moment the
  command closes its output, so a program waiting on an input that will never
  come is given the end of the file instead of keeping a process of the machine
  alive; a command that closes its own input still stops on its question, and
  the transcript still explains that one.  What remains unsupported is the
  **terminal** and not its input: `ssh` and `passwd` read `/dev/tty`, an editor
  draws on the screen, and a `sudo` that needs a password asks through polkit's
  agent.  The classic console asks the question as the prompt of its answer and
  prints the line it read; the console of two panes draws the open question at
  the end of the transcript and says in the invitation that Enter hands the
  line to the command.  The chain is proved end to end on a real `bash` in
  `core/shell/tests/test_mode.py`, and `docs/shell-mode.md` §4 and §6 and
  `core/shell/README.md` say the rule.

- **`sudo` in the shell mode, through polkit** — a line that begins with
  `sudo` is elevated: the polkit authority is asked and `pkexec` runs the
  program as its target user, in the directory the shell stands in.  The
  route is `core/shell/privilege.py`, and it is **not** the toolkit's
  `privilege.py` — nothing of that module is imported — because the two do
  opposite jobs: the toolkit's rewrites every `sudo` inside a command line a
  shell will read next, and this one owns the line and reports what it will
  do.  It is one program and its arguments: a pipe, a redirection, an
  expansion or a glob is refused, with the reason in the transcript, rather
  than handed whole to a root shell — a privilege route may not grant more
  than the operator wrote.  `--disable-internal-agent` keeps `pkexec`'s text
  agent from writing its question into the console's frame where no polkit
  agent is running, and `--keep-cwd` keeps `sudo make install` in the tree it
  was typed in instead of `/root`; a `pkexec` that knows neither flag is
  refused before a line runs.  `pkexec`'s own exit codes are translated:
  `126` is polkit's refusal, `127` a program it could not find.  Tested by 49
  lines-read tests and a live one that runs a real `pkexec`, skipped unless
  `TORVALDS_LIVE_PRIVILEGE=1`.

- **What the transcript says about a line — its question above its answer, its
  progress on one row, and the end of an elevated command** (#177).  Three
  readings the operator was left to guess at.  An answered question was written
  into the transcript *after* the answer: the pipe does not echo, the question
  reached the transcript only when the reader ended it — after the tool wrote
  the rest of its output — so `› yes` stood above the `[Y/n]` it answered.
  `ShellState.answered()` puts the question in first now, and the reader's
  second report of the same line — it reports the line it is writing after
  every piece it reads — is recognized and dropped, so the question stands
  once, above the answer.  A command that writes over its own row arrived as a
  column of half-written versions: `apt`'s `(Reading database… 45%` in a live
  run was two fragments in a transcript and nothing readable in either.
  `core/shell/runner.py` splits the stream with `rows()`, which reads a
  carriage return that does not begin a CRLF as the row starting again and
  keeps the last version of it, the way a terminal does — a CRLF still ends a
  line.  And a command that went through the window of polkit said nothing when
  it ended well: the plan was on the transcript above its output, its ending
  was not, and the operator left the console and ran `apt-cache policy jq` in a
  terminal of his own to find out whether it had run at all.  `ShellState.end()`
  takes the user the line was elevated to and writes the ending either way:
  `root · exit 0 · 1.2 s`.  A plain command still says nothing about an end
  that went well.

- **The shell mode — `\$` in, `\exit` out** — the console's second route to
  the shell, and the operator's: `\$` + Enter turns the *Markdown Document
  Viewer* and the command bar into a transcript and a line of their own, and
  every line typed there runs in the shell — no request to the model, no tool
  call, no tool timeout, no permission prompt, no tokens.  `\exit` + Enter
  gives the console back whole: the document at the place it was at, the request
  that was being written still in the bar, because the two views are **new**
  code with a state of their own and nothing of `MarkdownView`, of
  `render_footer()` or of the command registry was given a mode (#177).  The
  word is caught as the whole line before the runner is called, so `echo
  '\exit'` still runs, and the shared purpose — *give the console back* inside
  the shell, *end the run* at the console — is on the screen in the line's
  subtitle while the operator types.  A command of the shell streams its output
  as it is written (the error stream in its place, not at the end), its exit
  code is on the transcript when it is not zero, its **working directory** is
  carried to the next line, and `Ctrl+C` interrupts the group of the process.
  A command that wants input, a full-screen program and a `sudo` are not
  supported, and the pane says so before the operator finds it out
  (`docs/shell-mode.md`).  The word of the entrance carries the backslash
  of the other words of the console (`\exit`, `\clear`): a bare `$` is what a
  request to the model often begins with, and the key to a shell is not a
  character to be typed by accident.

- **The shell reaches the classic console** — `agent-torvalds-cli.py` switches
  into the shell too: `\$` alone at the `>>> ` prompt gives the line to the
  shell, every line typed there runs directly (no request to the model, no tool
  call, no tokens), and `\exit` alone gives the console back — while `\exit` at
  the console still ends the run, and `\$ ls -la` is still a request to the
  model.  The console reads **whole lines**, so the keys are not its business:
  it hands the line over and prints what the library appends to the transcript,
  which is what makes the output arrive as the command writes it and not after
  it.  `Ctrl+C` is a signal here and not a key, so while a command runs the
  handler is the shell's — it reaches the group of the process through the
  runner — and the handler of the agent is given back the moment the command is
  over: an operator who stops a `sleep` does not stop the agent.  The two words
  are in the command registry, so `\help` names the entrance in both interfaces
  (`components/cli_shell_mode.py`, `docs/shell-mode.md`).

- **`\skills` — the catalog in the pane** — every root the agent reads, in
  priority order, with the copy a later root overrides; a bundled skill is read
  in place (#171).

- **The branch, in the telemetry pane** — the pane names the branch of the
  project, after `Project`.  A detached HEAD is `feaf0e3 (detached)`; no
  repository says `not under version control`; no project, no row.  It is
  re-read after a tool that moves the branch, never per frame, and a project
  without a repository is given one at the load (#164).

- **The artifact says the run, not only its answer** — `Ctrl+A` writes two
  **unnumbered** sections: `## Operator Request` carries the words of the
  operator, and `## Agent Response` carries the exchange of the run — the
  questions the agent asked and the answers the operator gave, in the order
  they happened — then a rule, then the answer the pane showed.  The request
  left the identity header, which names only the session, the project, the
  model and the tokens: it was in the header because the header was the one
  place the run had it, and the run keeps it as a turn of `RunTranscript`
  since #161.  The sections are rendered **from that record** — pure data, no
  TUI, no asyncio — so the file and the pane cannot drift apart, and a
  `password` answer is `••••••` in both, because the mask lives in the seam
  that records the answer and this change does not move it.  The headings are
  unnumbered on purpose: the join is `cat artifact1 artifact2 > chat.md`, and
  a number in a heading would make the operator own the join — unnumbered,
  two artifacts read as one conversation in order, the request of the second
  run after the answer of the first (#162).

- **The request** — the question of the run is the first block of the
  document pane, above the first paragraph of the answer, and it is scrolled
  with the answer: `Home` brings it back, and a long request is wrapped whole
  rather than truncated.  It is not part of the document the state carries,
  so the artifact of `Ctrl+A` carries it once, in its own section.  The pane
  no longer says `### Current Query` over an empty document — the block
  replaces it.
- **The transcript** — a run reads as what it was: operator request → agent
  question → operator answer → agent response, per run and not per session
  (the operator, 2026-12-23).  The question names the kind of answer and the
  default; an answer that was not typed is marked `the default was taken` and
  carries the default itself, because *"the default answer must be written
  into view as well"*; a password answer is masked and never stored.  The
  question that waits for the operator is drawn in the title of the pane,
  where scrolling cannot take it — a question is capped by `hitl_question`,
  a request is not, so the request stays in the document where it can be
  whole.
- **The artifact follows the project** — `Ctrl+A` wrote into
  `~/.torvalds/artifacts/` while the agent was working in a project.  The TUI
  took the project path from the first entry of `list_projects()`, whose
  payload carries no `path` at all: the path was always empty, and an empty
  path means the home directory of the machine.  The path is now the root the
  agent runs in — `--project-path`, or the current directory — and it is set
  whether or not the registry can be read, because a place that depends on a
  lookup that may fail is a place that falls back to the home directory
  without saying so (the operator, 2026-12-23).

- **The key** — `Ctrl+A` saves the last answer to a file that outlives the
  pane.
- **The place** — `<project>/.torvalds/artifacts/` in a project,
  `~/.torvalds/artifacts/` otherwise.
- **The content** — the answer as shown, under a header naming session,
  project, model and tokens.
- **The refusals** — command output, a half-written answer and a cleared pane
  write nothing; two presses, two files.

### Changed

- **The shell leaves the console and becomes a library of the core** — the
  shell was written under `components/tui`, where a feature that the operator
  types a line into does not belong: the agent has two interfaces, the
  multi-window console of `agent-torvalds.py` and the classic CLI of
  `agent-torvalds-cli.py`, and a shell is wanted in both.  `ShellMode`,
  `ShellState`, `ShellLine`, `ShellRunner`, the two words and every line of
  their documentation are now **`core/shell`** — a plain Python library with
  no `rich`, no view and no terminal in it — and the console keeps only what
  draws: `ShellTranscriptView` and `ShellInputView` stay in `components/tui`,
  and `tui_app` is what gives them the two places of the layout.  Two couplings
  went with the move.  The **window** over the transcript is the view's, since
  the lines are wrapped to the width of the pane and a scroll that counted
  lines before the wrapping would count lines nobody sees: the state carries a
  request to follow the end — asked when the shell is entered and when a
  command is given, taken once by the drawing side — and the page keys go to
  the view.  A **paste** is text and not a key: the console cleans the control
  characters of the clipboard, which act on a terminal, and the library only
  puts the text into the line.  Nothing of the behaviour moved: the words, the
  whole-line rule, the streaming output, the directory, the exit code and the
  group that `Ctrl+C` reaches are the same, and `tests/test_tui_shell_mode.py`
  plus the new `core/shell/tests/` (state, runner, mode, and a boundary test
  that imports the library in a process of its own and fails if a `components`
  or a `rich` module comes with it) pass.  The documentation moved to
  `docs/shell-mode.md`, and its Part 2 now opens with the seam between the two
  layers.

- **The two entry points swap names** — `agent-torvalds-mw.py` is now
  `agent-torvalds.py`, and the classic console is `agent-torvalds-cli.py`, so a
  bare `python agent-torvalds.py` starts the console the agent is meant to be
  used in.  The swap is safe because the TUI is a strict superset: 22 top-level
  functions against the classic's 16, all 16 of them present, and 27 flags
  against 24 with none of the classic's missing.  The classic console is not
  lost — `--no-tui` reaches it in the same file, and so does a stdin that is
  not a terminal — and `agent-torvalds-cli.py` is kept for the script or the
  alias that names it, with this line and nothing else in the documentation,
  because two documented names for one program is the state the change leaves
  (#167).

- **Every reference follows the file it named** — the two names appear in 57
  and 40 files of the tree, and they swapped under those files, so each
  occurrence was re-read rather than replaced: a path that loaded the classic
  console loads `agent-torvalds-cli.py`, a path that loaded the TUI loads
  `agent-torvalds.py`.  A search-and-replace cannot make that decision — the
  string is identical before and after and only its meaning moves.  The
  examples whose output is read in a log or a terminal transcript now say
  `--no-tui` (`DEPLOYMENT.md`, `docs/ollama-setup.md`, `docs/logging.md`, the
  README), and the two tables that carried the mapping — the README module
  table and the tree in `wiki/Architecture.md` — were rewritten by hand.
  `CHANGELOG.md`, `investigate/` and `docs/proposals/` keep the names of their
  time (#167).

- **`README.md` 1,883 lines to 945** - the twenty-two sections are two tables,
  one line per module, each ending at the README that carries the rest.

- **`## Usage Examples` is gone** - every snippet lives in its toolkit's README,
  the chat ones in `chat_manager/README.md`; the `\question` and the timeout are
  in `docs/hitl.md`, and `## Running the agent` replaces the examples.

### Fixed

- **The report of the shell is not a byte of the output** (#180) — a command
  that printed `0x1e` lost every line after that byte, and the directory of the
  shell became whatever followed it.  Measured, driving the shell:

      $ printf 'a\n\036b\nc\n'
      ❯ a
        /tmp          <- a report the shell never wrote
      · now in b
        c             <- the directory of the shell is now "b\nc"

  The runner read the report of the shell by toggling on every `\x1e` of the
  stream, so any command could close the output early and name a directory —
  and a `git log` whose commit message carried the byte did exactly that.  The
  report travels on a **channel of its own** now: a pipe the runner opens for
  one command, whose number the `bash -c` line names, and that the shell writes
  the directory into when the line is over (`build_argv(…, report=fd)` and
  `_taken_report`).  Every byte of the stream is the output of the command, and
  no byte of it is a report: the reader lost its walk over the separators with
  it, the `SENTINEL` of the library is gone, and a directory whose name carries
  a line break comes back whole — the old report was a line, and a line ends on
  a line break.  Proved by three tests: a command that prints `0x1e` keeps its
  output and the directory it ran in, a line that reports nothing is the line
  and nothing else, and a `cd` into a directory whose name carries a line break
  comes back whole.

- **A line of the shell that stopped on a question says why** (#177) — the
  operator typed `sudo apt remove jq` and the transcript answered with the
  prompt of `apt`, the `Abort.` of the tool and `exit 1`: three lines that do
  not say the one thing that happened.  A command of the shell is given no
  input — the terminal belongs to the console — so `apt` asking `Do you want to
  continue? [Y/n]` reads the end of the file at once, takes *no* whatever the
  default of the marker is, and stops; and a refusal of the tool then reads
  like a refusal of the operator's own line.  `core/shell/question.py` reads
  the last three lines a command wrote — the markers `[Y/n]`, `[y/N]`,
  `(yes/no)`, and a line that ends with `?` and carries the verb of a prompt,
  which is how `rm -i` and `ssh` ask — and the transcript says it: *the
  question had no answer - a command of the shell is given no input; give the
  answer in the line itself (for apt, -y)*.  The reading is silent about a
  command that ended well, about a command the operator stopped, and about a
  question further back than the window, so no line of the shell is put under a
  failure of another kind.  The answer is never handed to the prompt: the
  escalated line stays one program with the arguments the operator wrote.
  Proving it end to end found the second half: **the exit code of a plain line
  was always `0`**, because the report of the directory is a command of the
  same shell and a shell answers for the last command it ran — so `false`, `ls
  /nonexistent` and every plain line that failed were reported as lines that
  ended well.  A line that needs root is not affected — `pkexec` is the process
  the runner waits for, and the code is its own.  `runner.STATUS` puts the code
  of the line aside before the report is written and gives it back as the code
  of the shell; a line that leaves the shell of its own (`exit 3`) still
  reports its own code with no directory, which is the fallback the reader
  already had.  Tested by the reading (25 cases), the transcript (nine), the
  runner's codes (`false` → 1, `sh -c "exit 7"` → 7, `exit 3` → 3) and one line
  end to end through a real `bash`.  Evidence: `investigate/shell-question/`.

- **The folder of the agent is ignored whole** (#175) — `**/.torvalds/`
  replaces the rules that named single pages, so project indexes stay out of
  git, and every project is given the wider rule.

### Tests

- **A test of the shell asked the machine whether it can elevate a line
  (#181)** — `core/shell/tests/test_mode.py::test_a_line_given_to_a_command_that_waits_is_its_answer`
  types `sudo apt remove jq` and answers its question.  The line reaches the
  runner only when `plan_command` can elevate it, and that plan is read off
  **the machine**: `find_pkexec` and `probe_pkexec` look for a `pkexec` with
  the two flags.  The developer's machine has one and the test passed; a CI
  runner has none, the `sudo` line was refused before anything ran, no command
  was there to ask, and the `y` of the operator was run as a command of its
  own — `assert [] == ['y']`, a new failure in the gate of a pull request that
  changed nothing of the shell.  The test is given a `pkexec` **of the shape**
  now — the stub the other tests of the route already use, which answers
  `--version` with both flags and starts nothing — so it proves the answer of
  a command that waits and not the polkit of the machine it runs on.  The
  whole suite was then run with `shutil.which("pkexec")` answering `None`:
  the same forty known failures and not one more, which is what a machine
  without polkit must give.

## [1.1.0] - 2026-12-22

### Added

#### The web search engine

- **The decision** - the search of the web is a module of the core,
  `core/web_search/`, and not a toolkit: a plain library that knows nothing of
  the agent, imports no framework and brings no dependency. The transport is the
  standard library, and the three engines it ships with need no account and no
  key - a search that requires a paid API to be written is a search that cannot
  be tested on the machine it runs on. The design is `core/web_search/README.md`.

- **The seam, twice** - `SearchProvider` is what an engine has to answer: a
  name, and a search that returns raw facts. `HttpTransport` is what a provider
  needs of the wire, and it is the reason the three parsers are proven against
  recorded answers: the suite opens no connection and waits for nothing, and an
  engine in another package attaches without importing the core.

- **The order is the contract** - the providers are asked at the same time and
  merged in the order they were given, because the score of one engine and the
  score of another measure different things; a result carries the score of its
  own provider or `None`, never a number the module made up. One engine failing
  is a search with fewer results, named in `failed` and explained in
  `warnings`; `SearchError` is raised only when no engine answered, so an empty
  list of results never means two different things. An untyped failure of a
  provider is caught and named with its type, because a search that dies for one
  broken engine has turned it into a dependency.

- **A page is one page** - the URL is canonicalised before the merge: the
  redirect wrapper of the engine is unwrapped, the tracking parameters and the
  fragment are dropped, the relative link is resolved, and a `mailto:` is not a
  result. What survives is the copy of the higher-ranked engine, and the count of
  what was dropped is reported instead of hidden.

- **The cache is on by default, and the rate limit is not** - five minutes and
  128 questions, a stale answer dropped rather than served, and the second ask of
  a question costs no request. The spacing of the requests of one provider is a
  parameter that defaults to zero, because a library that waits without being
  told to is a library that surprises.

- **The three engines** - DuckDuckGo reads the HTML endpoint: no contract, no
  version, no key, and its parser is what changes when the markup does.
  Wikipedia reads the MediaWiki API of one language, which is the documented
  answer and the honest counterweight to a page that has to be parsed. SearXNG
  reads an instance of the operator's own, configured through
  `TORVALDS_SEARXNG_URL` at the moment the engine is built and never guessed: an
  address nobody stated is a machine nobody chose. A refusal of the JSON format
  is reported as the failure it is, not as a search that found nothing.

- **A datacenter address is refused, and the refusal is named** - measured on
  2026-12-18: the `html` endpoint of DuckDuckGo, its `lite` sibling, `GET` and
  `POST` alike, answered **HTTP 202** with a bot puzzle while the API of
  Wikipedia answered normally from the same machine. The provider recognises
  the challenge and reports a refusal - *the search was refused, not answered
  with nothing* - because the engine did not say the web has no answer, it said
  it does not know whether the caller is a person. The distinction is what keeps
  the response of a search worth reading when an engine is silent.

- **The settings, and the file they live in** - the search is configured through
  the `[web_search]` table of `~/.config/torvalds/config.toml`, which the
  application already owned: `providers`, `searxng_url` and
  `wikipedia_language`, written into the template that `--write-default-config`
  produces and reported with its source by `\config`. The configuration is
  **optional** - no file and no variable asks DuckDuckGo and Wikipedia - and the
  file sits under the environment variables, so an operator who has
  `TORVALDS_SEARXNG_URL` in a shell profile keeps the engine the module had
  before the file existed. The core reads **no file**: `WebSearchConfig` takes
  the three values from anything that answers `get`, and `engine_from_config`
  builds the engine, so the search stays a library and the application keeps its
  settings. A value that cannot be used is refused by the key it was written
  under and never repaired silently: an engine that does not exist, an empty
  list, a repeated name, an address without a scheme, a language that is not a
  code. `default_engine` now delegates to the same builder, so the rule about
  the address exists once instead of twice. The gate stays green: 0 new
  failures, 4,762 passed.

- **The tests** - 201 of them, in 0.20 s, over a transport that is a table of
  answers: the result page of DuckDuckGo, the JSON of the two APIs, the failure
  of the wire, the challenge served with 202, the page two engines both found,
  the provider that raises something it never should, the log that must stay
  under DEBUG, and the settings - the defaults of an installation with no file,
  the order the file gives, the refusal of every value that cannot be used, and
  the join from the real `components.config.Config` to the engine that the file
  describes. `core/web_search/tests` is in `testpaths`, and
  `tests/test_no_stray_test_files.py` names it too - a suite that pytest does not
  collect is a suite the gate cannot see.

#### The web browser module — the package, dark

- **The decision** — the page the search finds is read by `core/web_browser/`,
  a second module of the core, not by the search, which returns a pointer
  and never fetches. The contract is *browsing*; today it is a static read.
  The design is `docs/proposals/web_browser_module.md`.

- **The seam** — `Fetcher` takes a URL and returns a `FetchedPage`: the *bytes*
  of a page and the facts of the request, never their interpretation. That is
  `PageView`, which does not know who produced the HTML, so the split is
  `fetch` / `parse`. Targets are numbered from one, unique by canonical URL;
  `kind` is a string, so a button is a new value.

- **The egress policy checks where the connection is made** — `http` and
  `https` only; loopback, private and reserved addresses refused after
  resolution. The connector connects to the validated address, and every
  redirect hop is rechecked. A refusal is a typed failure that says what
  was got, a suspicion is a warning, the budget is characters, not tokens.

- **Nothing the page declares is obeyed** — the XML declaration and the
  document type declaration, internal subset included, are removed before
  either reader sees the text. The floor is `lxml>=6.2.1`: CVE-2026-41066 is an
  XXE in the default configuration.

- **The dependency and the tests** — `trafilatura` and `lxml` + `cssselect`,
  the parsers imported inside the read, silently. 176 tests in 0.6 s, no
  socket, no name server; `core/web_browser/tests` is in `testpaths`; the gate
  stays green, 0 new failures.

#### The web toolkit — the search and the reader in the hands of the agent

- **The gap was never in the modules.**  `core/web_search` and
  `core/web_browser` were tested and **imported by nothing**: a library nobody
  calls is a capability nobody has. `toolkits/web-toolkit/` is the tool layer
  between a library and a model, at the six places this repository registers a
  toolkit, and adds no fetcher.

- **Five tools, one row of the menu** — `web_search` (ranked pointers, never
  the page), `web_open_page` (the page as Markdown, its links numbered),
  `web_follow`, `web_back`, `web_close` — under a new **Web** category.

- **`core/web_browser/session.py` is the one addition to `core/`** — the
  visited set, the history stack, a budget: ten pages, two steps of `follow`,
  8,000 characters a page that says `truncated` and may be asked for more.  That
  budget keeps this out of "an accidental crawler".

- **The text of a page is data, not instructions** — the notice rides in every
  tool result and in `RULE_WEB_UNTRUSTED` in both system-prompt templates: an
  injected instruction is a model error, not an agent defect.  The tools only
  read: a wrong answer, never a wrong `rm`.

- **A refusal is a sentence, not an exception** — the reader's eight refusals
  travel unchanged, plus `StaleTarget`, `BudgetExhausted` and
  `CrossOriginTarget`; the same-origin gate is a pause, not a control.

- **On by default**, unlike the RAG and the MCP servers; with both off there is
  no Web category.  `\web` and `\web-status` exercise the path without the
  model; `tests/test_web_toolkit_wiring.py` asks all six registration points.

#### Brave — the one engine that needs a key

- **The engine is where its key is** — `brave_provider.py` of the web toolkit,
  and not `core/web_search/providers/`. That module states the rule its three
  engines keep: no account and no key, and a keyed engine belongs where its key
  is. The key is `TORVALDS_BRAVE_API_KEY` in the environment and never a row of
  `config.toml`, because the template writes that file and `\config` prints it,
  and a secret that is printed is a secret in a log. It is the rule the project
  already keeps for `ANTHROPIC_API_KEY` and `SHODAN_API_KEY`.

- **The core learned one seam, and no engine** — `WebSearchConfig.from_config`
  takes `known`, `engine_from_config` takes `builders`; both are defaulted to
  what the module has always done, so nothing that exists today moves. A builder
  is a function of the shared transport, which keeps the promise that a search of
  four engines is one client and one cache. A name the settings accept and no
  builder can build is a `WebSearchConfigError` before the search runs, and not a
  `KeyError` in the middle of one.

- **An engine without its key does not refuse to exist** — a list of providers is
  assembled before the search runs, so `brave` is built, fails when it is asked
  and names the variable, while DuckDuckGo and Wikipedia still answer. The
  engine stays off unless the operator sets the key *and* names it in
  `web_search.providers`: the free tier of a plan is still a plan, and a search
  that spends somebody's quota is a search the operator turns on.

- **What is not in it, and why** — no Tavily, no Exa, no LlamaIndex web tool. The
  survey, the evidence and the two dead vendors are in
  `docs/proposals/web-search-providers.md`. An engine that returns page *text*
  instead of pointers would end the contract this toolkit is built on — a search
  is a pointer, and the reader is what pays for the page — so that is a decision
  of its own, not a provider file.

#### The second general-web engine — Bing

- **The address DuckDuckGo refuses is the address a server has** — measured on
  2026-12-18 from the machine whose `202` is recorded above: the HTML endpoint of
  Bing answered the same question with ten results and `HTTP 200`, under the user
  agent of the transport and with no cookie of any kind.
  `core/web_search/providers/bing.py` reads that page the way the DuckDuckGo
  provider reads its own — no key, no contract, a parser and a recorded fixture —
  and it is the general-web engine that works out of the box on a machine that is
  not somebody's laptop.

- **What the provider does not send, and why** — no limit, because the engine
  ignores one (measured: `count=5` was answered with ten blocks) and the engine of
  the module cuts the list; no region, because a market the caller only half
  states is a search that silently stops finding things (measured: `mkt=de-DE`
  was answered *no results*, in German, for a question that has ten results
  without it). What it does send is `setlang` for the language and `adlt` for the
  filter, both measured to reach the engine.

- **The wrapper of the engine is unwrapped where every wrapper is** — a result
  link arrives as `bing.com/ck/a?...&u=a1<base64>`, which is not a URL-encoded
  parameter and therefore not a row of `REDIRECT_PARAMETERS`;
  `normalize.bing_target` decodes it and checks what came out, and a wrapper that
  does not decode into a page of the web is still left alone.

- **An empty answer is still told apart from a refusal** — the block of an empty
  answer is `<li class="b_no">`, and it is asked for as a **class**, because every
  result page of the engine carries the letters `b_no` in its script. A page that
  carries neither results nor that block is a failure, reported as a page the
  provider cannot read.

- **The default list did not move** — `bing` is known, buildable, documented and
  tested, and `DEFAULT_PROVIDERS` is still DuckDuckGo then Wikipedia: a second
  request on every search is a cost the operator should choose, and the choice is
  one variable, `TORVALDS_WEB_SEARCH_PROVIDERS="bing,wikipedia"`.

#### The RAG of a project

- **The decision** — the retrieval of a project's code and documentation is a
  package of its own, `RAG/`, and not a feature of the agent: importable without
  `llama_index`, without `components` and without Ollama, and its suite runs
  offline. A module that reads the global embedding model of the agent can never
  be tested without the agent. The design is `docs/proposals/rag-module.md`.

- **The corpus and the chunk** — what the project claims (`git ls-files`, or a
  walk) minus an explicit policy, and every path left out is counted with its
  reason. A chunk is a character window of 1,000 with 100 of overlap that ends at
  a blank line, a newline or a space inside its final fifth, and it keeps the line
  numbers: a chunk is a `path:first-last` pointer into a file, not a substitute.

- **The manifest buys the second build** — the sha256 of every file's bytes and
  the identity of every chunk, so a `touch` embeds nothing, a changed line embeds
  the chunks of that one file, and a build carries the vector of every chunk whose
  text is unchanged; a changed chunk size is `IndexIncompatible` rather than a
  stale index. On this project: **77 embedded and 6,184 reused in 1.13 s**, and a
  build over an unchanged tree embeds nothing, writes nothing and says
  `untouched`.

- **The three verbs, and the store behind them** — `build()` reads the corpus,
  chunks it, embeds it and writes the index; `search()` embeds the question and
  returns the k nearest chunks with a score; `status()` says what the index holds,
  which files moved and why it is incompatible when it is. One truth, so the
  operator and the agent agree on whether the index is usable. The store is the
  matrix scanned whole — 5.2 ms a query — because an approximate index over six
  thousand vectors is a dependency bought with nothing; `Store` is a protocol, so
  a `pgvector` or LlamaIndex backend attaches behind it.

- **The model and what it costs** — `nomic-embed-text` over Ollama's batch
  endpoint, 768 dimensions, 64 texts to a request, and `EmbedderUnavailable`
  naming the model and the address when the server is absent. No new dependency
  came with it. A first build of this project: 381 files, 6,238 chunks, 6,194
  calls in **97 requests** and **53.19 s**; one search **184.6 ms**.

- **The accuracy, measured and published** — 4 of 10 questions found with one
  retrieval, 7 of 10 in the top five, and the misses are named, not explained
  away. `test_integration.py`, the only file with a model in it, asserts that 7 as
  a floor: the score of the day, so it says "no worse", not "good".

- **The toolkit and its boundary** — `toolkits/project-rag-toolkit/` offers
  `search_project(query, k=3)` and `project_index_status()`: locations and text,
  never a written answer, because prose that cannot be checked against the source
  is not retrieval. The engine raises and never decides that a failure is
  unimportant; the adapter decides, because an agent that dies for a missing
  knowledge layer has turned it into a dependency — and an untyped failure is a
  defect, not a sentence. Off by default: without `TORVALDS_PROJECT_INDEX=true`
  there is no index, and no tool that can only answer "there is no index" reaches
  a caller.

- **The contract of testability** — six rules, each a test that fails when the
  rule is lost: the import puts nothing of the agent in `sys.modules`; no offline
  path opens a socket; no module-level state, and only `settings.py` reads the
  environment; exact chunk counts on a fixture corpus; every path the tests write
  is a parameter; and the suite runs alone, with no model and no database.

- **The README of the engine** — `RAG/README.md`: what the package is, the four
  commands and their exit codes, the corpus and the nine reasons a path is left
  out of it, the chunk and the line numbers that make it a pointer, the four
  files of an index and the rename that keeps a half-written one unreadable, the
  settings, the typed failures and who decides about them. The numbers were in
  the proposal and the interface was in the docstrings; there was no one page an
  operator could read before the first build.

- **Not wired into the agent** — the two tools are defined, tested and handed to
  nobody: the orchestrator, the retriever and the tool selection are untouched.
  Connecting them opens a question this change does not answer — whether retrieval
  belongs in the prompt or behind the retriever.

#### The agent reaches any MCP server

- **The feature** — the agent can now drive any program that speaks
  the **Model Context Protocol**. A filesystem, a database and a browser
  are such programs, and so is any program that embeds an MCP server in
  itself. The client does not know which one it talks to — it speaks the
  protocol, and the protocol is the same for all of them.

- **The transports** — the client speaks the three transports of the
  specification: **Streamable HTTP** (one POST per message, the
  session id and the protocol version in headers), **stdio** (the
  server is a child process, the messages are newline-delimited JSON
  on its pipes) and **SSE** (the older HTTP+SSE transport).

- **The toolkit** — `toolkits/mcp-toolkit/`, with the two halves every
  toolkit of this project has: the reusable library half
  (`transport.py`, `session.py`, `protocol.py`, `errors.py`,
  `server.py`, `config.py`, `materialize.py`) has **no** LlamaIndex
  imports, so it also works as a plain library, and the adapter
  (`agent_mcp_toolkit.py`) is the one module that knows about the
  agent framework.

- **The materialization** — the tools of a server become the tools of
  the agent, and they are handed to the **retriever** rather than to
  the prompt. The model finds the ones that fit the question and not
  the whole catalog: the catalog is paid for once, at the start of the
  session, and it never enters the conversation. The naive design —
  every tool of the server in the prompt — costs 4944 tokens on every
  request, three quarters of the window of the operator, for a feature
  that most requests never touch.

- **The name is prefixed, never rewritten** — a tool of a server
  carries the name of its server in front of its own name
  (`mcp__example__TaskToolset.CreateTask`). The words the retriever
  looks for survive the prefix; a rewrite would remove them. The
  collisions are checked **after** the sanitizing and not before:
  two names that differ only in a dot become one name of the model,
  and the second of the two would be unreachable.

- **The hint** — one sentence of configuration per server, its
  `description`, is prepended to the description of every tool of that
  server. It is the bridge between the two vocabularies: the server
  describes its tools in the language of the protocol (*toolsets*,
  *schemas*, *annotations*) and the model asks in the language of the
  task (*tasks*, *projects*, *deadlines*). The measurement of the
  investigation says it plainly — the retriever finds **0 of 8** of the
  meta-tools of the server as the server names them, **2 to 4 of 8**
  once they are renamed and hinted, and **7 to 8 of 8** once the tools
  of the server are materialized.

- **The escape hatch** — a server that hides its catalog behind
  meta-tools is marked with `tool_search = true`, and its meta-tools
  are kept **always on**, the way the skill tools are always on: the
  model has to be able to ask for a tool it cannot see. The cost is
  the four schemas, and it is paid by every request.

- **The configuration** — the servers live in a file of their own,
  `~/.config/torvalds/mcp.toml`, next to the configuration of the
  agent. The file is **optional**: without it the agent has no MCP
  tools and runs as it does today, and the absence of the file *is* the
  "off" state. `components/config.py` is not touched — a list of
  servers is not a flat value, and the file of the agent holds one
  value per setting.

- **The failure is a warning** — a server that is not running, a file
  that cannot be parsed, a server that answers with something the
  protocol does not allow: none of them stops the agent. The boot
  goes on, the tools of the other servers are there, and the log says
  which server did not answer and why.

- **The servers are not a category of the menu** — the startup tool
  selection asks which **toolkits** to load, and the servers of the
  operator are not a toolkit choice: the operator has already made it
  by writing the file of the servers. The tools of the servers are
  therefore always with the agent, and the menu shows the categories
  of the other toolkits only. The rule lives in the toolkit
  (`is_mcp_tool()`), and the selection module asks the toolkit for it.

- **The credential is the agent's** — a server that wants a bearer
  token says so with `auth`, and a `401` is not a broken protocol: the
  transport asks the provider for a credential, and the provider is what
  knows how to get one. The reason the request could not be authorized
  travels back as `McpAuthError`, so the tool call fails with a sentence
  instead of a stack trace.

- **The sign-in runs in the agent** — a server that wants OAuth says so
  with `auth = "oauth"`, and the toolkit does the rest: the metadata the
  server points at (or the issuer named in the block, for a server that
  does not answer `401`), PKCE, a loopback on a port the kernel chooses,
  the consent screen, the code, the token, and the refresh before it
  expires. No bridge, no Node, no package fetched from the registry at
  the moment of a call, and no long-lived token held by a third-party
  program. The token is kept in `~/.config/torvalds/oauth/<name>.json`,
  `0600` inside a `0700` directory, written through a temporary file.
  Measured on the Gmail server of Google: thirty tools listed without a
  token, the first call refused until the sign-in ran, and a token
  forced into the past refreshed without a consent screen.

- **The evidence** — the design is of record in
  `docs/proposals/torvalds-mcp-client.md`, and the measurement behind
  it is in the investigation of the MCP interface.

### Removed

#### The llama.cpp orchestrator is gone

- **The file is deleted** — `agent-torvalds-cpp.py` was a third
  orchestrator, the one that ran the agent on a local GGUF model through
  `llama.cpp`.  It was an artifact of the work on the local model, and
  the agent runs on Ollama.

- **The dependency goes with it** — `llama-index-llms-llama-cpp` was
  declared in `requirements.txt` for that file alone, and it was the one
  requirement that pulled `llama-cpp-python`: no prebuilt wheel, compiled
  from source, so a C/C++ toolchain had to be on the machine to install
  it.  The requirement is gone, and the note in `requirements-ci.lock`
  and in `docs/ci.md` that named it as deliberately absent from the lock
  is gone with it.

- **The two tests that read the file are gone** —
  `tests/test_llm_errors.py` held one that read the source of the
  orchestrator to prove that its chat path holds the message and not the
  frames, and `toolkits/db-toolkit/tests/test_package_layout.py` held
  one that read it to prove that it star-imports the database adapter.
  Both read a file that is not there any more, and both were deleted
  with it.  The star import itself is still a contract of the adapters,
  and the tests that hold it are still there.

- **The documentation follows** — `README.md`, `chat_manager/README.md`
  and the wiki (`wiki/Architecture.md`) named the orchestrator; they do
  not any more.

### Fixed

#### The parser was loaded with a warning that belonged to nobody

**The message.**  The first `read_page` of an interpreter printed two lines of
a `DependencyWarning` before the page it was asked for: *SOCKS support in
urllib3 requires the installation of optional dependencies*.

**Where it comes from.**  `trafilatura.downloads` imports
`urllib3.contrib.socks` while it is itself being imported.  urllib3 warns from
there when PySocks - its optional SOCKS extra - is absent, and the import then
fails with `No module named 'socks'`, which trafilatura catches: it runs
without proxy support.

**Why it is not this module's warning.**  The transport of `core/web_browser`
is `http.client`, and trafilatura's own downloads are never called - a page
arrives at the parser already fetched.  The message is about a transport
nothing here uses, and the README had grown a paragraph explaining it away.

**The fix.**  The parser is imported under a filter that ignores that one
message, at the single site that imports it.  It is the message that is
silenced, and not the warnings of the module: every other one still reaches
the caller.  The load is quiet, and the page is unchanged.

**The evidence.**  A raw `import trafilatura` writes the warning to `stderr`
on a machine without PySocks, and the guarded import writes nothing.
`core/web_browser/tests/test_seam.py::TestLoadingTheParserIsSilent` holds it
in a fresh interpreter - the parser is loaded once per process, so an
in-process test would observe nothing either way.

#### The report of a request stood under the answer as its last paragraph

The report of the request follows the answer in the document pane, and a blank
line was the whole of the separation between them.  On a long answer the title
of the report read as the last paragraph of the answer: the operator asked for
a line between the two, with a little air around it.

The document of the pane is now the answer, a rule, and the report —
`format_answer_with_report`, the one place that builds it, so the separator and
its padding cannot be written twice.  The rule is drawn by markdown across the
whole of the pane, the same way at two thirds of the width and in the full
width of the body, and it carries **one blank line on either side**; the
trailing blanks of the answer are cut before the rule is put in, so an answer
that ends in blank lines does not push the rule away from itself.  The rule is
not part of the report: the report of a request still opens with its title, and
the twelve tests of its form are unchanged.  Four tests hold the rule, the
padding on either side of it, the answer that ends in blanks, and the report
that still carries no rule of its own.

#### The report of a request reached one window and not the other

The console of `agent-torvalds.py` ends a request with the panel `Request
<id>`: the duration, the calls, the tokens, the tools and the number of their
invocations.  The TUI collected the same statistics, through the same
`RequestStatsHandler`, and then handed them to the telemetry pane — a running
counter of the session — and to the cache.  A run of the multi-window agent
ended with the answer and nothing that said what it had cost.

The report of a request is now one list of rows, `request_report_rows`, and
both windows read it: the console builds its panel from it, and the document
pane of the TUI carries `format_request_report` — the same rows as markdown —
under the answer.  A label written twice is a label that drifts the day one of
the two is changed.  The panel of the console is unchanged, byte for byte, and
twelve tests hold the report to its rows; the one that reads the document pane
of the TUI fails without the fix.

The pane shows the report as a list, and not as a table of markdown — a table
of `rich.markdown` is drawn with `box.SIMPLE`, so the vertical borders are gone
and a row reads as one torn line; it needs a header the report does not have,
so the empty header was drawn as three blank lines and a rule; and its cells
would carry the icons of the panel, which are narrow code points with the
variation selector `U+FE0F` — two cells for Rich, one for a terminal without
the emoji presentation, which tears the frame of the pane.  The pane carries
the words and no icons, one fact per line.

#### The active project block of the prompt renders — and it never had

`PROJECT_CONTEXT_TEMPLATE` carried `${confidence:.2f}`, which
`string.Template` cannot read, so `generate_prompt(question)` raised before
printing a line; the substituting code formats the confidence now.  The block
stays skipped too — nothing passes a question to `build_system_prompt()` yet;
that is the change of `docs/proposals/project-aware-agent.md`.  Six tests,
five failing without the fix.

#### The sign-in printed its address to nobody

The command the documentation gives the operator is
`python -c "from toolkits.mcp_toolkit.oauth import main; ..."`, and the
configuration of logging sat under `if __name__ == "__main__"` — a block
that the `-c` form never runs. The address of the consent screen was
logged into nothing, and a sign-in that wanted a browser looked exactly
like a command that hangs. The configuration moved into `main()`, the
root logger stayed at `WARNING` so the requests of `httpx` no longer
bury the address, and the answer of `webbrowser.open` is read: it
returns `False` instead of raising when no browser starts, and the
address is repeated as a warning when it does.

#### The tests of the log read the environment of the operator

- **The bug** — `add_logging_arguments()` read `os.environ` **directly**,
  while every other function of the module — `resolve_config()`,
  `resolve_timestamp()` — takes the environment as an argument.  The
  environment variables of the log are the **default** of the flags, so
  the shell of the operator changed what the tests saw.

- **What it cost** — the operator set `TORVALDS_LOG_MAX_SIZE=100KB` to
  watch the rotation, and two tests that check the **default** of the
  code failed: they read `100KB` where they meant to read `10MB`.  The
  gate reported them as new failures, and the build could not proceed.
  The same held for `TORVALDS_LOG_TIMESTAMP` and for the parity test
  between the two orchestrators.

- **The fix** — `add_logging_arguments()` takes the environment as an
  argument, like its siblings.  An **empty** environment means *no
  environment*: the defaults of the code stand, whatever the shell of the
  operator carries.  The tests that check a default ask for the empty
  environment, and the tests that check the environment set it.

- **The evidence** — the tests pass with `TORVALDS_LOG_MAX_SIZE=100KB`
  and with `TORVALDS_LOG_TIMESTAMP=utc` in the environment, and they fail
  again when the injection is removed.

#### The log of the TUI carries the date and the time

- **The log of the TUI could not be read.**  While the TUI is up, the log
  goes into a file and never onto the screen — the operator decided on
  2026-11-13 that the log must go into the file, not be painted over the
  layout.  The handler of that file was built by `build_file_handler()`,
  and it carried **no formatter**: the standard library wrote the message
  and nothing else, so the file held

  ```
  the log file was rotated
  ```

  — no date, no time, no level, no name of the logger.  The TUI is the
  mode the agent spends its time in, and its log could not be read.

- **The handler carries the formatter now.**  `build_file_handler()` sets
  it, and the file of the TUI holds the same line as the stderr:

  ```
  2026-12-05T23:40:45+0200 [INFO] components.file_logging: the log file was rotated
  ```

- **The evidence:** `investigate/log-timestamp/` — the report and the
  probe.

#### The pointer of the log names the file with the highest number

- **The bug** — `RotatingFileHandler` numbers the generations the other
  way round: the live file becomes `agent.log.1`, so the highest number was
  the oldest file, and the pointer could only name the unnumbered file.

- **The fix** — the rotation runs upwards: the file with the highest number
  is written, a rollover creates the next number, and the pointer always
  names the highest number.

- **The pointer is the log path** — `agent.log` is the pointer and the
  agent writes through it, so the operator's path follows the rotation.
  `--log-symlink` gives it a second name.

- **The old layout is taken over**, not thrown away: the files are renamed
  once, the content kept.  A filesystem that cannot hold a symlink
  falls back to the old layout, and the operator's path holds.

- **The evidence** — `investigate/log-file-rotation/`: the five invariants
  of the upwards rotation (R1–R5) against the shipped code, and five
  deliberate drifts the harness catches.

#### The log is not filled with the debug entries of the parser

- **The bug** — `markdown-it-py` writes a DEBUG line for every block rule
  it tries, and the root logger sits at the level of `--log-level`, so
  every one of them went into the file.  The log rotated every minute.

- **The fix** — the level of the `markdown_it` logger tree is lowered to
  `WARNING`.  The parent covers every child, and the root logger keeps
  the level the user asked for.  A document rendered through `rich` at
  the DEBUG level wrote **69 `entering` lines**; after the fix, **0**.

#### The level of the third-party libraries is a setting of the file

- **The change** — `markdown-it-py` and `httpx` offer no switch of
  their own, so the lever is the logging hierarchy.  The helper moves to
  `components/third_party_logging.py` and the level becomes the setting
  `logging.third_party_level` (`TORVALDS_LOG_THIRD_PARTY_LEVEL`),
  never more verbose than the agent's level.

- **`httpx` is lowered as well** — it writes one INFO line per request.
  **`llama_index` is not lowered** — its loggers describe the workflow
  of the agent.  **The tests** — `tests/test_logging_noise.py`.

#### The pane counts the threads that run, and not the threads that ended

- **The operator asked** for the number of the threads of the tree to
  be the number of the threads that are **alive** — a process that
  ended holds no thread, and the threads it had are not among them.

- **The bug** — `thread_count` in `core/proc` summed the threads of
  every process the tree reported, the ones that ended included.  A
  process that is reported one last time, with the numbers it had, was
  counted with the threads it had, and a zombie — dead, and waiting to
  be reaped — was counted as well.  The pane showed a number that grew
  with the work the tree had done, and not with the work it was doing.

- **The fix** — the total counts the threads of the processes that are
  still running: a process that is not a zombie and that has not
  exited.  The *Threads* row of the *Processes Monitoring* pane shows
  the number of the module, and the pane does not add the dead threads
  back.

- **The tests** — `core/proc/tests/test_monitor.py`,
  `tests/test_tui_process_view.py`.

### Added

#### The process monitor writes to the log — under the DEBUG level

- **The module writes to the log** — `core/proc`, at the **DEBUG**
  level and no other, and it adds no handler.

- **The tests** — `core/proc/tests/test_logging.py`.

#### The pane of the processes counts the threads of the tree

- **The operator asked** for the number of the threads the tree of the
  agent uses — the tasks the agent and the processes below it run.

- **The total of the tree carries the threads** — `thread_count` in
  `core/proc`: the threads of the root and the threads of every
  descendant of it.  The threads are counted the way they run: only
  the threads of the processes that are still running are counted.

- **The pane shows the number** — the *Threads* row of the *Processes
  Monitoring* pane, right under the *Processes* row.

- **The tests** — `core/proc/tests/test_monitor.py`,
  `tests/test_tui_process_view.py`.

#### The cadence of the read of the tree is a setting of the file

- **The operator asked** for the interval between two reads of the tree
  of the agent to be a setting of the configuration file, and for the
  value of it to be in **milliseconds**.

- **The setting** — `processes_monitoring.pull_interval_ms` in the file,
  and `TORVALDS_PROCESSES_MONITORING_PULL_INTERVAL` in the environment.
  The file speaks in the unit the operator counts in, and the agent
  converts it into the seconds its own clock wants.  The default is
  1000 — a second, which is what the agent has always used.

- **A cadence that is too short is refused** — under 10 ms, with a
  warning, and the default stands: a read that is faster than that
  costs more than it tells.

- **The pane says the cadence it runs with** — in seconds when it is a
  second or more, and in milliseconds when it is not, so that a cadence
  of 250 ms is not rounded away to 0.2 s.

- **The tests** — `tests/test_config.py`, `tests/test_tui_process_view.py`.

#### The panes of the TUI are remembered — the state of the agent is a file

- **The operator asked on 2026-12-02** for the panes to be remembered
  between the runs.

- **The state of the agent is a file of its own** —
  `~/.local/state/torvalds/state.json`.  The project may have one —
  `<project>/.torvalds/state.json` — which wins, key by key, and is
  never created.

- **The names are the ones the operator reads** — `sidebar_view`:
  `telemetry`, `process` or `none`; `progress_pane`: `true` or
  `false`.  The panes are restored before the first toggle and saved
  when they change; a bad value is refused with a word.

- **`\state`** — the effective state and where it came from.
  **`\state forget`** — the agent forgets on command, and the panes
  follow.

- **The documentation** — `docs/state.md`.  **The tests** —
  `tests/test_state.py`, `tests/test_tui_state_persistence.py`.

#### The process monitor — `core/proc`

- **The module `core/proc` reads the tree and says what it costs.**  It
  reports the CPU, the memory, the I/O and the state of a process and
  of every process below it, and the total of the tree counts the
  children with the process.

- **The rules the interface keeps are the reason it looks the way it
  does:**
  - a **share needs two samples** — the first one has `percent = None`
    and `warm = False`, and the module never invents a zero for a
    number it does not have;
  - **one core is 100 %**, the convention of `ps` and of `top`;
  - **a field that may not be read is `None`**, the sample carries
    `complete = False` and the snapshot carries a warning;
  - **the identity of a process is `(pid, start_time_ticks)`** — a pid
    the kernel gave to another process is not the process it was;
  - **a zombie holds nothing** — its memory is zero and it is left out
    of the memory of the tree, and the CPU it burned is still its own;
  - **a process that was re-parented stays in the tree** — the kernel
    gives the children of a dead process to the nearest subreaper, and
    the child that keeps working is exactly the one a naive reading of
    `/proc` loses;
  - **a process that is gone is reported one last time**, with the
    numbers it had — a command that ran and ended still shows what it
    cost.

- **The memory of a tree has two numbers, and they are not the same.**
  `pss_bytes` is the truthful total; `rss_bytes` is the cheap one, and
  it counts the shared pages once per process — in the measurement of
  the investigation, two processes that shared an interpreter counted
  19 540 kB of RSS and 7 393 kB of PSS, a factor of **2.6**.  Both are
  carried, and the README of the module says which is which.

- **The module is built on a seam.**  `ProcessReader` is the protocol a
  backend implements, and the reader of `/proc` is the reference
  implementation of it.  The reader returns **raw facts** and never an
  interpretation; the model, the monitor and the machine are written
  against the protocol, not against the reader.  A backend built in
  another language replaces the reader and nothing else.

- **The tests are of two kinds:** against a **synthetic** `/proc` — a
  directory of files, and not one process is started — and against a
  **real tree**, where the CPU that is measured is compared with the
  CPU that `ps` reports, the way the probe of the investigation
  compares them.

#### The processes of the agent are on the screen — `Ctrl+R`

- **The operator asked on 2026-12-02** for a view of the processes, in
  the place of the *Agent Telemetry & State* pane:

  > *the next step is to create a new TUI view like "Agent Telemetry &
  > State" for process info representation, this new window will be
  > hiden by default and will be present only by hitting specifiec
  > hotkey combination, adn it will replace the "Agent Telemetry &
  > State" view so so by typing Ctrl+t wil hide process infor view abd
  > vice-versa by typing special hotkey conbination*

- **The new pane is the second view of the bottom of the sidebar.**  It
  takes the place of the telemetry pane, and only one of the two is on
  the screen: `Ctrl+R` brings the processes and the telemetry leaves the
  place, and `Ctrl+T` brings the telemetry back and hides the
  processes.

- **The pane is hidden at the start.**  A pane nobody asked for is a
  pane that takes the place of the one they did ask for, and the
  operator asks for it with a key.

- **The pane shows the tree of the agent** — the agent itself and every
  process below it — with the CPU, the memory and the state of every
  one of them, and the machine they run on:
  - the share of the CPU of the tree, in the convention of `ps` and of
    `top` — **one core is 100 %**;
  - the memory of the tree with **both** numbers — the proportional
    size, which is the truthful one, and the resident size, which is
    the cheap one;
  - every process of the tree, with its **pid**, its name and what it
    costs — a pid is what the operator would give to a signal.

- **A number that is not there is a dash, and not a zero.**  A share of
  the CPU is a difference between two samples, and the first sample of
  the tree has no sample before it: the pane shows a dash until the
  second sample gives the number a real one.  A tree that cannot be
  read is **said** in the pane, and not hidden.

- **The tree is read in the background**, and the read is cheap: a
  sample of the tree of the agent costs well under a millisecond.  How
  often it happens is a setting of the file —
  `processes_monitoring.pull_interval_ms`.

- **The pane says what it costs to be fresh.**  The *Update* row
  carries the cadence the tree is read with, and what the last pull
  cost — the read of the tree, the read of the machine, and the
  putting of both into the state.  Before the first pull the row is a
  dash: a cost that has not been measured is not a number.  The
  painting of the frame is **not** part of it — the pane is painted
  on every frame, whether a pull happened or not, and that cost
  belongs to every pane and not to the pull.

- **The focus follows the view.**  The operator was reading the
  telemetry and asked for the processes: the focus follows them, because
  the keys of a pane are the keys of the pane that has the focus, and a
  hidden pane has no keys.

- **The key is `Ctrl+R`**, and it is in the `[hotkeys]` section of the
  file of the configuration like every other one of them.

- **The tests:** `tests/test_tui_process_view.py` — the two views of the
  bottom of the sidebar, the focus that follows, the dash of a number
  that is not there, the tree in the pane, and the update row with the
  measurement of the pull behind it.

#### The tools that are loaded are named on the screen of the tools

- **The operator asked on 2026-11-27** to see the tools that are
  loaded, and not only the categories they came from:

  > *the tools are selected on start-up as it is and we can see what
  > tools was selected by viewing tools using command \tools, since for
  > now I can see tools in the "Agent Telemetry & State" like this
  > "Operating System, Project Management +1 more" which is not very
  > informative*

- **The one place that showed the choice was the telemetry row**, and
  the row names the **categories** — the operator picked a category, and
  the row says so.  The names of the tools themselves were nowhere: the
  screen of `\tools` listed every tool of every toolkit and the screen
  of `\tool-list` listed them again, and neither of them said which
  ones the agent holds.

- **The screen of the tools answers two questions at once:**
  - the **loaded** tools are named one by one, with their category, and
    the count says how many of them there are;
  - the list of every **available** tool marks the ones that are held.

- **The mode of the retriever is not a lie.**  Every tool is *indexed*
  there and only the ones the retriever pulled in for the question that
  runs now are *held* — so the screen says that, and the tools it
  pulled in are the ones it marks.  The retriever writes them down: a
  recording retriever hands out the same tools, in the same order, and
  tells the console which ones they were.

- **One truth, two screens.**  The loaded tools are measured by the
  orchestrator and handed over in the state of the console; the screen
  of the tools and the **Tools** row of the telemetry panel are rendered
  from the same measurement, so they cannot disagree.

- **The tests:** `tests/test_tui_tools_loaded_view.py` — the marks on
  the list, the names of the loaded tools, the counts of the menu, the
  words of the three scopes, and the recorder of the retriever.

#### The document pane scrolls itself

- **The pane had no auto scroll.**  The answer is written while the
  operator watches it, and the window stayed where it was: he read the
  beginning of an answer that was still being written.

- **The window follows the end of the answer.**  The pane carries a
  `PaneScroll`:
  - it follows the end while the answer is written;
  - `Up`, `Down`, `Home` and `End` move it, and the answer does not move
    it back;
  - a finished answer leaves the window at its last lines;
  - a new document opens at its beginning.

- **The subtitle says what the operator cannot see.**  It says that the
  answer is being written and that the window holds its place when he
  scrolled away from the end, and nothing about the end it follows — the
  operator asked on 2026-11-27 for that statement to be removed.

- **The evidence:** `investigate/tui-autoscroll/probe_autoscroll_live.py`
  — the probe that builds the real application and streams a real
  answer.

#### Every tool call shows its arguments in the progress pane

- **The operator asked on 2026-11-23** for the arguments of every tool call
  to be on the screen of the *Workflow & Tool Progress* pane — and not only
  the ones of the shell:

  > *currently only execute shell command shows a list of arguments in
  > Workflow & Tool Progress window, I think the same must be applied to all
  > tools call*

- **The rule was written for one tool.**  The line under the name of the tool
  was built out of two hard coded names — `command` for the shell, and
  `file_path` for a tool that happens to have one — and every other argument
  of every other call was thrown away.  The operator saw `✔ write_file (0ms)`
  and did not see the file that was written, the folder it was written in, or
  the text that was written in it.

- **The arguments of a call are a property of the call, and not of the
  tool.**  The rule is a module of its own now —
  `components/tui/tool_arguments.py` — the way `path_display.py` is the rule
  that hides the home:
  - a call with **one** argument shows the **value** alone — the name of the
    only argument would only add noise, and the command of the operator keeps
    the look it has had since it is shown whole;
  - a call with **several** arguments names them — `name=value`, one argument
    per line, so that the operator can tell which argument is which;
  - an argument that was **not given** is not shown — a tool that is called
    with `path=None` was called without a path;
  - a value that carries **more lines than the pane shows** is **folded**:
    the head of it is shown, and the marker says how many lines were left out
    — `… 294 more lines …`.  The body of a file is not a line of the pane,
    and a pane that carries it whole is a pane that carries nothing else.

- **The state keeps the truth.**  The record of a task carries the
  **arguments** of the call, as they were given, and not a string that was
  built out of two names.  The pane decides how much of them is shown, and
  how — the way it decides where the home of the operator is hidden: the home
  is hidden on the screen and not in the state, and the arguments are not cut
  in the state either.

- **The probes of the earlier investigations read the field.**  The
  record of a task carried a `details` — a string that was built out of
  two hard coded names — and three probes of the repository read it: the
  probe of the home, the probe of the autoscroll and the probe of the
  order of the tasks.  They read the **arguments** of the call now, the
  way the pane reads them, and every one of the three passes.

- **The seam between the workflow and the pane is checked too.**  The
  checks of the rule feed the state directly.  The last check of the
  probe and the three last tests walk the road the workflow walks: the
  `ToolCall` event of the framework, the real `EventConsumer`, the real
  `TuiEventAdapter`, and the real panel.  The event is broken on purpose
  — the arguments are dropped on the way — and the check and the three
  tests fail while the others keep passing.

- **The evidence:** `tests/test_tui_tool_arguments.py` — 29 tests — and
  `investigate/tui-tool-arguments/`, the report and the probe, which drives
  the real panel from the real state.  The gate of the repository stays
  green: 40 known failures, 0 new, 0 fixed.

#### No user path of the machine ever leaves it

- **The operator stated on 2026-11-23** that the agent may expose a user
  path in the text, in the code and in the commits it generates, that this
  is **completely forbidden**, and that the rule has to be strict:

  > *the agent should never ever expose user path to the external
  > resources, like github*

- **The rule is Rule 7** of `DEVELOPMENT_RULES.md` — *Never expose a user
  path to anything outside the machine*.  It forbids **every** user path —
  the home, the name of the account, the working copy, the private folders
  of the disk — and it forbids it in **every** place the path can leave:
  the source, the documentation, the message of a commit, the body of a
  pull request, the body of an issue, the body of a comment, and the answer
  the agent gives to the operator.  The published form is the generic one:
  `~`, `/home/<user>`, `operator@example.com`, `<project>`.

- **The check is a script** — `scripts/check_no_user_paths.py` — and it
  reads the tracked files, the messages of the commits and the free text
  of a pull request, of an issue and of a comment.  It finds a path by
  the **shape** of a home (`/home/<account>`, `/Users/<account>`,
  `C:\Users\<account>`), which is known everywhere, and by the
  **identity** of the machine it runs on — the account, the home, the
  private folders of the working copy — which is **computed** at runtime
  and never written down.  The placeholders a documentation writes
  (`/home/user/...`) are left alone.

- **The test fails the build** — `tests/test_no_user_paths.py` — and the
  workflow `.github/workflows/user_paths.yml` reads the surfaces that are
  **not** files of the repository: the body of a pull request, the body
  of an issue, the body of a comment, and the commits of a pull request.
  That is where the path of the machine reached the outside before the
  check existed — the rule was written on 2026-10-29, after the home of
  the operator was found **in the body of a pull request**, and the fix
  was made in the body, not in a check.

- **The agent is told.**  The rule is in the operating instructions of
  the agent — the system prompt, which both orchestrators read from
  `components/system_prompt.py` — so it is in front of the agent at every
  invocation, and not only in a file the agent reads once.

- **What is already published was measured.**  The history carries the
  name of the account of the operator: the tree of **379 of the 525
  commits** holds it, and the messages of two commits carry it as well —
  the check reads them on its own: `python
  scripts/check_no_user_paths.py commits`.  The tree of the repository is
  clean; the history is not.

- **The operator answered the question on 2026-11-30: the history stays
  as it is.**  The name of the account in the commits of the past is
  **not** removed — a rewrite of the history and a force-push are not
  wanted, and what is already published is acceptable:

  > *do not toch acount name let it be as it is, it is ok*

  The decision changes nothing in the machinery, because the machinery was
  built for it: the **gate** reads the commits that are **new** — the
  range of the pull request — and the audit of the whole history is a
  **report for the operator**, not a gate.  The tree of the repository is
  clean, the new commits are checked, and the old ones stay as they are.

- **The rule still holds for everything that is written from now on.**
  The name of the account is not published again — not in the source, not
  in the message of a commit, not in the body of a pull request.  What is
  already published is not published again by the change that leaves it
  alone.

#### The panes of the TUI scroll, and they hide

- **The operator asked on 2026-11-21** for three things:

  > *scrolling of the "Workflow & Tool Progress"*
  > *hide/show "Agent Telemetry & State"*
  > *more will be added so the solution must be easy extended*

  and for the decisions that shape the work: the hot-keys are **separate from
  the help command**, the keys the **operating system takes are not ours to
  bind**, the **selected pane has to be highlighted**, and the bindings are
  **configuration** — in the file the operator already has.

- **The reader names the modified keys.**  There was no key that could carry a
  hot-key: the terminal sends `Ctrl+T` as the control byte `0x14`, and the
  reader dropped it — it was not printable.  `Ctrl+Up` arrived as
  `ESC [ 1 ; 5 A` and the reader said `"UP"`: **the modifier was thrown away**.
  `F1` … `F12` arrived as `ESC [ 11 ~` and the reader said `"ESCAPE"`, and
  `Alt+A` arrived as `ESC a` and the reader said `"ESCAPE"` — **the character
  was lost**.  The reader names `CTRL_A` … `CTRL_Z`, `CTRL_UP`,
  `SHIFT_DOWN`, `F1` … `F20` and `ALT_a` now.  The four bytes another key
  already claimed keep their name: `Ctrl+H` is still `BACKSPACE`, `Ctrl+I` is
  still `TAB`, and `Ctrl+J` and `Ctrl+M` are still `ENTER`.

- **The Shift+Enter is still not a key of the command bar.**  The operator
  decided on 2026-11-20 that the bar carries no line break key.  The reader
  may now *name* the sequence, and the application still drops it: the text
  of the operator never changes by a key nobody can see.

- **The hot-keys live in one table** — `components/tui/hotkeys.py`.  It holds
  the keys of the command bar and the hot-keys of the panes, and it is **the
  only list**: the `\keys` screen is rendered from it.  `KEYBOARD_SHORTCUTS`
  and the `keyboard_shortcuts` flag **left** the command registry — the
  registry describes the **commands**, and the hot-keys describe the **keys** —
  and the "Keyboard Navigation" block **left** the `\help` screen.  The
  `\keys` command is registered like every other command, so it is *named* in
  the `\help` screen, as a command.

- **A new hot-key is a row and a method.**  The row goes into the registry,
  the method into the application, and **no other file changes**: the
  `\keys` screen, the footer hints and the tests pick it up by themselves.

- **The recent tool tasks are shown upside down, and the task that runs now is
  pinned on top of the pane.**  The operator asked on 2026-11-22: *please
  make sure the tool task grow down so that current executed is always on top
  of the window* — and again, later on the same day, with the words that say
  what the list is: *the Recent Tool Task must be shown in the upside-down,
  so data structure that shows recent tool task must be stack and the
  current executed command must be on top of the window the previous task
  must be below currently runned task and so on*.  The structure that carries
  the recent tool tasks is a **stack**: the newest completion is on the top
  of it, the task that ran before it is right below it, and the one before
  that is below that.  The list **grows down**: a task that is done is pushed
  on the top of the stack, and the tasks that were done before it go down.
  The task that runs now is drawn **above** the window of the pane, so the
  history that the operator scrolls cannot take it away, and the pane does
  not carry it twice.  The window below it is the stack of the tasks that
  are done and it is stuck to the **top** of that stack — the current
  position of the work — so the newest completion is on the screen, and the
  window scrolls there by itself while a command runs.  §16.1 of
  `docs/tui/hotkeys.md` records the decision and how to reverse it.

- **The anchor keeps the operator where he is.**  A new tool task is inserted
  at the end the window follows, and the window does not jump: the operator
  who has scrolled away keeps the task he is reading, and the operator who
  has not keeps the current one.

- **Six lines of content were cut off, and there was no way to see them.**
  The progress pane showed the newest task first, so the lines that did not
  fit were the lines of the *oldest* task — and the command
  `git status --short && python -m pytest tests/ -x --tb=short` ran with no
  way to reach it.  PR #106 made the command whole when it is shown; this is
  the other half of that work: the command must also be **reachable**.

- **The height is the one the layout really uses** —
  `layout.map[layout["progress_pane"]].region.height`, less the two lines of
  the border.  It is the same principle as `progress_pane_width()` in PR
  #106: *the number is the one the layout really uses*, not the one the source
  guesses.

- **The pane that has the focus is marked, and not guessed.**  Three marks,
  together: the **border is brighter** (`cyan` → `bright_cyan`, `magenta` →
  `bright_magenta`) — and the *content* is never dimmed, a dimmed command is a
  command the operator cannot read — the **title carries the marker `▶`** in
  front of the icon, and the **subtitle says where the operator is**
  (`▲ 10/21 │ ▼ 9 more`).

- **A printable character always goes into the input, and it takes the focus
  back.**  The operator is never trapped in a pane: he scrolls the progress
  pane, he types a character, and he is at the command bar again, with the
  character in the buffer.  The chords are global for the same reason — a
  chord carries no text, and it cannot eat what is being written.

- **A hidden pane leaves the layout, and its sibling takes the space.**
  `Layout.visible = False` collapses the pane, and the whole sidebar goes to
  the pane that is left: the progress pane goes from 42×17 to 42×34.  There is
  **no rebuild of the layout tree** and **no new ratios**, and the visibility
  is applied from the state on every frame, so it is idempotent and it
  survives a resize.

- **The notice of the TUI moved to the header.**  It was drawn in the
  telemetry pane — and hiding that pane would have **silenced every message
  the TUI gives the operator**, including the message that says the pane is
  hidden.  The header grows by one line while a notice is up, the mechanism
  `fit_footer()` already uses for the footer.

- **The bindings are configuration**, in the `[hotkeys]` section of the file
  the operator already has — `~/.config/torvalds/config.toml`.  A value
  replaces the default of its action **and frees the key the action had**; an
  empty value unbinds the action; a chord the operating system takes, a
  chord that cannot be read and a chord that two actions ask for are
  **refused**, with a warning, and the default stands.  **A refusal is never
  a crash** — the TUI starts, the default stands, and the operator is told
  which setting of which file was refused and why.  It is the rule the rest of
  the configuration file already follows: *a broken file is a warning, not a
  failed boot*.

- **The keys the operating system takes are not ours to bind.**  The reader
  puts the terminal into *cbreak* mode, and cbreak is **not** raw mode:
  `ISIG` and `IXON` are left exactly as they were.  The kernel takes
  `Ctrl+C`, `Ctrl+\` and `Ctrl+Z`; the terminal takes `Ctrl+S` and `Ctrl+Q`
  — and `Ctrl+S` **freezes the screen** — and the four bytes of the
  backspace, the tab and the enter; the desktop takes the `Alt` chords.  The
  letters that are left are `A B E F G K L N O P R T U V X Y`, and the default
  bindings use two of them — `Ctrl+T` for the *T*elemetry pane and `Ctrl+P`
  for the *P*rogress pane.  **A test refuses any binding that the terminal,
  the kernel or the desktop would eat**, so a hot-key that the operating
  system would swallow can never be added.

- **The TUI says that the configuration file was created.**  The classic
  agent tells the operator when the template was written; the TUI created the
  file silently, and the message was lost in the screen the TUI takes over.
  It is shown in the header now.

- **The evidence:** `tests/test_tui_hotkeys.py` — 44 tests —,
  `tests/test_tui_pane_scroll.py` — 27 tests —, the extension of
  `tests/test_tui_input_reader.py`, and `investigate/tui-hotkeys/`, the report
  and the probe, which drives the real application with the keys the operator
  presses.  The gate of the repository stays green: 40 known failures, 0 new,
  0 fixed.

- **The documentation:** `docs/tui/` — the documentation of the multi-window
  console, and `docs/tui/hotkeys.md`, the hot-keys of the TUI: the operator's
  guide in the first part, the design and the implementation in the second.

#### The document pane is the selected pane from the first frame

- **The operator asked on 2026-11-22**:

  > *I see that focus mark apears only when I hit Tab so it does not have
  > default selected window, the default one must be markdown document
  > window and the focus mark must apears on start up on this window*

  He was right: the focus was the **command bar** by default, and the
  command bar carries no mark.  So the TUI showed **no mark at all** until
  the operator pressed `Tab` — and the mark that was meant to answer
  *which pane is the selected one* appeared only after the operator had
  found it himself.  The pane that has the focus is marked in three ways
  (a brighter border, the marker `▶` in front of the icon, and the
  subtitle that says where the operator is), and none of the three was on
  the screen at the start.

- **The default focus is the document pane now.**  It is the pane the
  operator reads the most, and the pane the keys `PgUp`/`PgDn` scroll.  The
  mark is on the screen from the first frame: the brighter border and the
  marker `▶` in front of the icon of the pane.

- **The price of the mark, and it is a real one.**  The keys of a pane are
  live while that pane has the focus, so `Up`/`Down` scroll the document
  at the start, and not the history of the command bar.  `PgUp`/`PgDn`
  scroll a **page** of the document, and not six lines.  `Esc` gives the
  focus back to the command bar, and the history is there again — the rule
  of §11.4 stands: the operator is never trapped in a pane, and the first
  printable character brings the focus back to the command bar.

- **The paste takes the focus back too.**  The change above exposed a hole
  in the rule of §11.4: the text of a paste goes into the input, but the
  paste was the one path into the input that did **not** take the focus
  back.  The operator pasted a question of several lines and the arrow keys
  scrolled the document instead of walking his cursor.  The paste takes the
  focus back now, the way a printable character and an `Alt` chord do.

- **The evidence:** `tests/test_tui_pane_scroll.py` — 34 tests — three of
  them for the startup: the document pane has the focus, it carries the
  marker, and the progress pane carries none.  `tests/test_tui_hotkeys.py`
  — 49 tests — the cycle of the focus starts in the document pane and
  wraps around, and a paste takes the focus back.
  `tests/test_tui_multiline_input.py` — 47 tests — the history of the
  command bar is walked when the command bar has the focus.  The gate of
  the repository stays green: 40 known failures, 0 new, 0 fixed.

#### The document pane carries the focus mark too

- **The operator asked on 2026-11-22** for the focus mark on the markdown
  document view:

  > *I would like to have a focus mark on markdown document view as well,
  > does it make sence?*

  It makes sense — and the documentation had **already promised it**: §3 of
  `docs/tui/hotkeys.md` says that the **document pane** is `blue` and
  `bright_blue` when it is selected.  The implementation never kept that
  promise: `MarkdownView.render()` was not even asked whether the pane had
  the focus.  The two panes of the sidebar carried the marker `▶` and the
  brighter border, and the document pane — the pane the operator reads the
  most, and the pane the keys `PgUp`/`PgDn` scroll — carried **only** the
  third of the three marks, the subtitle.

- **The mark is the same mark.**  `FOCUS_MARKER` and `FOCUS_GAP` come from
  `components/tui/hotkeys.py`, and the marker stands **in front of the icon**
  of the pane, the way it stands in front of the icon of the progress pane
  and in front of the icon of the telemetry pane.  The border of the document
  pane is the brighter one of the two: `blue` → `bright_blue`, and
  `yellow` → `bright_yellow` while the agent is busy.  The *content* is
  never dimmed — a dimmed answer is an answer the operator cannot read.

- **The evidence:** `tests/test_tui_pane_scroll.py` — 31 tests — four of
  them for the document pane: the marker is there when the pane has the
  focus, it is not there when the pane does not, the border of the focused
  pane is the brighter one, and the marker stays **in front of the icon**.
  The gate of the repository stays green: 40 known failures, 0 new, 0 fixed.

#### The command of a tool is shown whole

- **The operator asked on 2026-11-20** for the whole command of a tool on
  the screen of the *Workflow & Tool Progress* pane — and for the command to
  be **split** when it does not fit on the screen:

  > *✔ execute_shell_command (33ms) └ cd ~/projects/agent-torvalds &&*
  > *such info is useless — can we print an entire command arguments? If an
  > entire shell command does not fit the window size it must split it*

- **The detail was cut at forty characters.**  `DETAIL_WIDTH = 40` was a
  number of the source, and the pane is a third and a half of the width of
  the terminal — 28 cells at 80 columns, 42 at 120, 56 at 160.  The cut
  landed at an arbitrary place, and what it cut away —
  `us --short && python -m pytest tests/ -x` — is the part of a command that
  says what the command does.

- **The command on the screen was not the command that ran.**  The detail
  went into `Text.from_markup()` without being escaped, and Rich reads the
  square brackets of a command as markup: the text between them was dropped.
  `ls [abc] && echo "x" > out.txt` was shown as `ls  && echo "x" > out.txt`.
  The defect was found while the cut was measured — it is the same defect:
  the screen did not carry the command.

- **The whole command is shown now, and it is split to the width of the
  pane.**  A word that does not fit beside what is on the line goes on the
  next one; a word that does not fit on a line of its own is cut, and a
  **path** is cut at the separator that fits, so that the name of a folder is
  not cut in the middle.  The spaces between the words are kept — a command
  carries spaces that mean something — and only the spaces at the break of a
  line are gone.  The lines after the first one are indented under the text
  of the first one, so that a command that takes several lines reads as one
  command.

- **The pane knows how wide it is.**  `progress_pane_width()` computes the
  width of the pane the way Rich divides the layout — the remainder of the
  division is carried to the next column — and the check asks the **real**
  layout for the region of the pane and compares it with the number that is
  computed.  A Rich that divides its layout another way is caught by the
  check, and not by a pane that splits its text in the wrong place.

- **The evidence:** `tests/test_tui_progress_detail.py` — 24 tests — and
  `investigate/tui-progress-full-command/`, the report and the probe, which
  drives the real panel from the real state at the widths of the terminals
  the operator uses.  The gate of the repository stays green: 40 known
  failures, 0 new, 0 fixed.

#### The text the agent gets is the text the operator wrote

- **The operator withdrew the Shift+Enter on 2026-11-20.**  The bar carries
  no line-break key: the sequence a terminal sends for the Shift+Enter is an
  escape to the reader, and the application drops it — so the text of the
  operator never changes by a key nobody can see.  The lines of the input come
  from a paste.

- **The text is not stripped on its way to the agent.**  The line break at the
  end of the text is the end of the message, and it is not a part of it; the
  line breaks inside the text, and the indentation of a pasted block, are.  The
  command that is *matched* is still the text without the spaces around it:
  `\exit ` is the `\exit` command, and a text of spaces is not a command at
  all.

- **The evidence:** `tests/test_tui_multiline_input.py` — 44 tests — and
  `investigate/tui-multiline-input/probe_multiline_input.py`, which drives the
  real reader from a pseudo-terminal and asks what it made of the Shift+Enter.
  The gate of the repository stays green: 40 known failures, 0 new, 0 fixed.

#### The command bar invites the operator to press Enter

- **The operator asked on 2026-11-20 for two things in the command bar** —
  *"I would like to see the invitation to press Enter like it is in the agent
  question mode and the user's message does not occupy an entire input
  window"*.

- **The bar had no invitation.**  The agent-question mode is a grid of two
  columns — the question of the agent and its answer on the left,
  `[Enter to confirm]` on the right, on the line the answer is typed on.  The
  command bar was a grid of *one* column while there was text in it, and the
  hot commands — the only thing that ever stood on the right of the bar —
  were hidden exactly then.  Nothing on the screen said what Enter does with
  what the operator wrote.

- **The message took the whole window.**  The text of the operator was
  wrapped at the whole width of the bar — 92 cells at a terminal of 100
  columns — and the invitation had no place to stand.

- **The bar is a grid of two columns now, the way the agent-question mode
  is.**  While there is text in it, the bar is 75% / 25%: the text of the
  operator on the left, the invitation on the right.  The text has a column of
  its own — 68 cells at a terminal of 100 columns — and the message does not
  take the whole window any more.

- **The invitation stands in the lower right corner of the bar.**  It is a
  cell of the right column, and the cell is put on the last line of the bar
  — the place the agent-question mode has its own invitation, which stands
  on the line of the answer under the question.  The operator asked for the
  two to be in the same place on 2026-11-20, and they are: the same column,
  the same right edge, the same number of rows below them.  The invitation
  does not walk with the cursor — it is a fixed cell of the bar.

- **The empty bar is untouched.**  The hot commands keep their column, and
  they are exactly as visible as they were: the probe renders the empty bar
  the old way and the new way and compares the two lines of the screen.

- **The evidence:** `tests/test_tui_command_bar.py` — 11 tests — and
  `investigate/tui-command-bar-invitation/probe_command_bar.py`, which renders
  the real panels at the width of a real terminal.  The gate of the repository
  stays green: 40 known failures, 0 new, 0 fixed.

#### The text of the command bar moves to the next line when it reaches the end of the view

- **The operator asked on 2026-11-20 for the text of the command bar to
  move to the next line when it reaches the end of the view** — *"like
  it does it in the agent question mode"*.  The reference is exact: in
  the agent-question mode the question of the agent is wrapped by Rich
  and the panel grows to hold the wrapped lines.  The text of the
  operator was not treated that way at all.

- **The text was cut at the edge of the view, and the cursor went with
  it.**  Rich wraps a text inside a panel, but a word that is longer
  than the column is *ellipsized*, not folded — and the text of the
  operator is one long word as far as Rich is concerned when it has no
  spaces in it.  Everything past the edge of the view was gone, and the
  cursor — a cell with a style of its own, drawn on the character under
  it — was not on the screen at all.  The operator was typing into the
  void, and could not see where he was.

- **The model behind it was the reason.**  `components/tui/input_text.py`
  knew the text as a string of *logical lines* — the parts between the
  line breaks of the buffer — and the view was a window over those.  A
  logical line wider than the bar had no place in that model: it was
  one line, and the bar had one line for it.

- **The text of the bar is now seen in lines of the screen.**
  `wrap_lines(text, width)` returns the lines the text takes, and the
  offset of the first character of each one.  A text that reaches the
  end of the view moves to the next line: the line is broken at the
  last space that fits, and a word longer than the view is folded over
  the lines.  No word is lost — the space at a break is eaten by the
  break, and nothing else is.

- **The bar knows how wide it is.**  `input_text_width()` in
  `components/tui/layout_manager.py` is the one place that answers *how
  many cells the bar gives the text of the operator*: the column of the
  text — three quarters of the bar, the way the question of the agent
  and its answer have one — less the prompt, 68 cells at a terminal of
  100 columns.  The number is measured, not guessed.

- **The bar draws the lines itself.**  `_input_markup()` renders one
  line of the panel per line of the view, and the cursor is drawn on
  the character under it — in the line the text moved it to.  A line is
  never wider than the view, so Rich never wraps it a second time.

- **The cursor walks the lines of the screen.**  `Up` and `Down` walk
  the lines the operator sees, and the history is reached at the first
  line of the view, as it was reached at the first line of the input.

- **The bar is still three lines.**  A text of any length is seen
  through a window of three lines that follows the cursor — the
  guarantee of the previous change is kept, and a long text no longer
  makes the bar taller than the screen.

- **The evidence:** `tests/test_tui_multiline_input.py` — 42 tests, 8 of
  them for the wrapping — and
  `investigate/tui-input-wrapping/probe_input_wrapping.py`, which
  renders the real panels at the width of a real terminal.  The gate of
  the repository stays green: 40 known failures, 0 new, 0 fixed.

#### The size of the context is in the telemetry panel of the TUI

- **The operator asked for the size of the context to be visible while
  the agent works.**  The log line of 2026-11-04 — *"I need to see in the
  log the context size in tokens and size of bytes.  So when request is
  made to LLM I want to see current context size"* — is in a file in
  another terminal, and the multi-window console has a panel that shows
  the state of the agent while it works.  The size of the context was not
  in it.

- **The panel shows the measurement that already exists.**  The agent
  measures the prompt before every request (`measure_context()` in
  `components/context_metrics.py`), and the log line is rendered from
  that measurement.  The panel renders **the same** `ContextSize` — in
  two lines instead of one:

  ```
  Prompt │ 39,691 tok (4.0% of 1M window)
         │ 75 msgs · 155.6 KB
  ```

  A second measurement would be a second number that can disagree with
  the first, and the operator would have to work out which one is the
  truth before acting on it.

- **The share of the window is coloured.**  Green below 50%, yellow from
  50%, red from 80%: a context that is three quarters full is a context
  the operator has to know about before the next tool result lands in
  it.  An estimated number (no tokenizer available) says so with `≈`.

- **The observer is called before the logging flag is checked.**
  `--no-context-log` turns the **log** off — it does not turn the
  readout on the screen off.  An operator who does not want the size of
  the prompt in the log file still wants to see it while the agent
  works.

- **The agent does not know about the TUI.**  The measurement reaches
  the panel through an observer (`agent.context_observer`) that the
  multi-window console installs.  The classic console has no panel, and
  the observer stays `None`.  An observer that raises never takes the
  run down: a size is never worth a run.

- **The sidebar was left alone.**  The telemetry pane grew by two lines —
  four at the width of a narrow terminal, where the value of a row wraps.
  At 120×40 (the reference size) and at 80×30 the readout is complete
  and nothing else is lost.  At 80×24 — the smallest supported
  terminal — the readout keeps its first line, the tokens and the share,
  and the bottom of the panel is cut, as it was before.  The alternative
  (the telemetry pane taking two thirds of the sidebar) was measured
  too: it buys the second line of the readout at 80×24 **only**, and it
  costs the progress pane its tool tasks at every size — 3 → 0 at 80×24,
  6 → 2 at 80×30, 6 → 5 at 120×40.

- **The design is in `investigate/tui-context-readout/`.**

#### The manual test of the question of the agent and of the password of root

- **The operator asked for it on 2026-11-10:**

  > *now I need a manual test to be able to test hitl and sudo passwrod,
  > since I have notices that running hitl question to operator and sudo
  > pkexec with UI Authentication dialog may be related to the issue with
  > hidded input in terminal*

- **The probes measure the hidden typing *for* the operator.**
  `investigate/tui-hidden-input/probe_hidden_input.py` and
  `investigate/privilege-terminal-echo/probe_privilege_terminal.py` render
  the TUI into a buffer of their own and measure it there — the typed
  text is on the screen, the terminal is given back.  What they cannot do
  is put the operator in front of the thing and ask *do you see it?*.

- **`scripts/manual_hitl_privilege_test.py` drives the real components in
  the terminal of the operator.**  Nothing is simulated: the layout, the
  panels, the reader and the input module of the TUI are the production
  ones, and the privilege part runs the production
  `execute_shell_command` of the Linux toolkit, behind the production
  gate.

  | Part | What the operator does | What is measured |
  |---|---|---|
  | the question of the agent | the real TUI is drawn, and the answer is typed into its footer | the answer arrives; the typed text is on the screen; the answer line is not cropped away; the terminal echoes again afterwards |
  | the password of root | a `sudo` command is run, and polkit asks for the password **in a window** of the desktop | the window opened; the terminal echoed again afterwards |

- **The two questions are not the same thing, and the script says so.**
  The question of the agent is asked *in the terminal* — the TUI draws
  what the operator types, so the text has to be on the screen.  The
  password of root is asked *in a window*, and the terminal of the
  operator is not involved in it at all.  What the two share is the
  state of the terminal: an application that owns the screen switches
  the echo off, and that state belongs to the **terminal**, not to the
  process.

- **The comparison is one flag away.**
  `--privilege-mode sudo` runs the command as it was written: the
  password is then asked on the terminal, and the terminal hides what is
  typed while it is read.  That is the path the hidden typing was
  reported on — and the script measures that the terminal is given back
  afterwards, even when the timeout kills the `sudo` in the middle of the
  question.

  ```bash
  python scripts/manual_hitl_privilege_test.py            # both parts
  python scripts/manual_hitl_privilege_test.py hitl       # only the question
  python scripts/manual_hitl_privilege_test.py privilege  # only the password
  python scripts/manual_hitl_privilege_test.py --privilege-mode sudo
  ```

#### A predefined question can be asked with `\question`

- **The operator asked for it on 2026-11-10:**

  > *I also noticed that it may happen after the agent runs HITL and asks
  > the operator a question, so I need a predefined hardcoded test — when
  > the operator runs a predefined command, for example `\question`, the
  > agent must run HITL to ask some predefined question for the operator.
  > The agent should not run any tools, just ask the question and process
  > the response.*

- **The HITL path could only be tested through the model.**  Every
  question the agent asked came out of an answer of the LLM: the model
  had to decide to ask, and the question had to survive the detection.
  A report that "the agent never asked me anything" therefore had two
  possible causes — the model did not ask, or the HITL path did not
  deliver the question — and nothing told them apart.

- **`\question` asks a question that is known.**  The command takes a
  question from a bank of **predefined** questions and asks it through
  the *real* HITL path: the question is rendered by the event consumer
  and the answer is collected by the input module, exactly as the answer
  of an agent question is.

  | Command | What it does |
  |---|---|
  | `\question` | Ask the next predefined question — the bank is walked in turn. |
  | `\question <id>` | Ask that exact question: `text-01`, `yesno-01`, `menu-01`, `password-01`. |
  | `\question list` | List the predefined questions. |

  The bank holds one question per input type — `text`, `yesno`, `menu`
  and `password` — so a run of the command covers every kind of prompt
  the HITL path can produce.

- **No tool is run, and the model is never called.**  The command tests
  the HITL path and nothing else: a failure of the command says
  something about the machinery, and nothing about the model or the
  tools.

- **The answer is processed, and the report is honest about it.**

  | Rule | Why |
  |---|---|
  | a timeout is reported as "nobody answered", never as an answer | the operator has to be able to tell the two apart — rule 5 of the development rules |
  | the passphrase of a `password` question is never echoed | a secret does not belong in a report |
  | the answer is not written into the conversation memory | a test answer must not become the context of the next turn of the agent |

- **The round trip was in one place, and it had to come out of it.**  The
  rendering of the question and the collection of the answer lived in
  `EventConsumer._on_agent_question`, which sends the answer into a
  workflow.  The command has no workflow — there is no agent to answer —
  so the round trip was pulled out into `EventConsumer.ask_question()`,
  and the workflow path calls it.  One implementation, two callers: a
  question asked by the agent and a question asked by the command travel
  the same road.

- **The tests are in `tests/test_hitl_question_command.py`** — the bank
  agrees with the rules of the detection, the question travels the HITL
  path, no tool is run, the answer is processed, a timeout is not an
  answer, a secret is not echoed, and the command asks nothing when the
  Human-in-the-Loop is off.

#### A command that needs root asks for the password in a window

- **The operator asked for it on 2026-11-09:**

  > *in the linux toolkit we can run a command so we need a solution to
  > handle 'sudo' in the command please consider "pkexec" it must run UI
  > window with a request to user to type sudo password*

- **`sudo` reads the password from the terminal, and the terminal of the
  agent is not a terminal the operator can answer.**  The TUI puts the
  terminal into cbreak mode — `components/tui/input_reader.py` does it
  with `tty.setcbreak`, which switches the echo off, because the
  application draws the screen itself.  A `sudo` prompt written into that
  terminal is painted over by the next frame, and the keystrokes are read
  by the input reader of the TUI, which never hands them to `sudo`.  The
  command hangs until the timeout kills it, and the operator is never
  asked anything.

- **A `sudo` in a command of the Linux toolkit is escalated through
  `pkexec`.**  `pkexec` asks **polkit** for the authorisation, and polkit
  puts the question in a **window** — the window the operator is already
  looking at.  The password never touches the terminal the agent is
  drawing on.

  ```
  sudo systemctl restart nginx
  → pkexec --keep-cwd systemctl restart nginx
  ```

  The rewrite is narrow on purpose:

  | Rule | Why |
  |---|---|
  | only a `sudo` **in command position** is rewritten | `grep sudo /etc/sudoers` is not an escalation |
  | `--keep-cwd` is always added | `pkexec` runs a program in the home of the target user, `sudo` does not |
  | `--disable-internal-agent` is added when the terminal belongs to an application | it stops `pkexec` from asking on the terminal — the thing this is about |
  | `--user` carries `sudo -u` over | `pkexec --user www-data cmd` runs the program as `www-data` |
  | the flags `pkexec` cannot express are dropped, and the drop is reported | `sudo -E` keeps the environment; `pkexec` sanitises it anyway |
  | `sudo -l`, `sudo -v` and `sudo -e` are left alone | they do not run a program, and `pkexec` cannot do them |
  | everything else is left byte for byte | the redirections, the quotes and the spacing survive |

  The command line is **scanned**, not matched with a regular expression:
  the scan knows where a shell starts a program and where it does not, so
  a `sudo` that is only an argument is left alone.

- **The measurements are in
  `investigate/linux-privilege-escalation/`.**  `pkexec(1)` was read on
  the machine of the operator, and the behaviour was measured there:

  | What | What it showed |
  |---|---|
  | `pkexec --keep-cwd /bin/pwd` | the working directory is kept — without the flag it is the home of the target user |
  | `pkexec --keep-cwd --user nobody /usr/bin/id` | `sudo -u` carries over, and it needs `--keep-cwd` as well |
  | `pkexec --disable-internal-agent` | without a graphical agent, `pkexec` **waits** (the command was still running after 8 seconds, and was killed) — so the toolkit only uses `pkexec` when there is a display **and** an agent |
  | `pkexec --version` → 126 / 127 | 126 is a dismissed dialog, 127 is "not authorised" — both are reported, neither is retried |

- **The password is never handled by the toolkit.**  polkit asks the
  operator, and the toolkit only ever sees the exit code.  There is
  nothing to leak, because there is nothing to keep.

- **The agent can say what is going to happen.**
  `check_privilege_backend()` reports whether a window will open, and the
  description of the two execution tools tells the model to warn the
  operator that a window is about to appear.

- **An escalated command gets 300 seconds** instead of the usual thirty:
  the window stays open until somebody answers it.  A timeout the caller
  asked for is respected.

- **The library half keeps its dependency profile.**  `privilege.py` is
  built on the standard library alone — `subprocess`, `os`, `shutil`,
  `re`, `shlex`, `dataclasses`, `termios` — and the toolkit still has no
  third-party dependency at all.

- **The tests are in `toolkits/linux-toolkit/tests/test_privilege.py`.**
  They are offline: no test runs `pkexec`, and no test opens a window.

#### A failed model request is sent again when the model server failed

- **The agent stopped when the model server answered 500.**  The failure
  of the report:

  ```
  2026-11-09 08:00:29,622 [ERROR] components.event_consumer: EventConsumer.consume_events: exception: Internal Server Error (ref: bc97453e-2f9e-4a09-a5c4-7ee1eb1e6e2a) (status code: 500)
  ollama._types.ResponseError: Internal Server Error (ref: bc97453e-2f9e-4a09-a5c4-7ee1eb1e6e2a) (status code: 500)
  ```

  A 500 from Ollama means the **model died** — out of memory, or a crash
  while it was loading.  The request was fine, and a request that is
  fine is worth sending again.  The agent sent it once and gave up.

- **The request is now sent again when the failure is worth it.**  The
  new module `components/llm_retry.py` tells the two kinds of failure
  apart:

  | The failure | Sent again? |
  |---|---|
  | 500, 502, 503, 504, 429, 408 | yes — the server, not the request |
  | a connection that never came about | yes |
  | a server that did not answer in time | yes |
  | 400, 401, 403, 404 | no — it will fail the same way |
  | an error in the body of the response | no — the server said why |

  `RetryingOllama` is the LLM of the agent with that rule.  It wraps
  `astream_chat` and `achat`, and sends the request again when the
  failure passes.

- **The retry is around the request, not around the run.**  The tools
  that already ran are not run again, the conversation is not lost, and
  the answer of the attempt that works is the answer of the request.

- **The retry is bounded, and it is a setting.**  `llm.max_retries`
  (2 by default) and `llm.retry_delay` (2 seconds by default) are in the
  configuration file, with the environment variables
  `TORVALDS_MAX_RETRIES` and `TORVALDS_RETRY_DELAY`.  The wait grows
  with every attempt — 2 seconds and then 4 seconds with the default,
  which is three attempts in all.  `max_retries = 0` turns the retry
  off.

- **The failure of a retried request is written to the log as a
  warning**, so the operator sees that the server stumbled and that the
  agent carried on.

- **The evidence is in `investigate/llm-server-500/`.**  The probe
  (`probe_server_500.py`) is read-only and prints what the log holds
  after one failed request, whether the request is worth sending again,
  and how many times it is sent.  Before the change: one request, no
  answer.  After: two requests, an answer.

#### The export of a session, as JSON

- **The operator asked for a JSON export on 2026-11-08:**

  > *"can we export chat history as json?"*

  The text export is for a person to read.  A program that has to read
  the same session was left with a transcript and a problem: the role,
  the text, the thinking and the tool calls were all inside one line,
  separated by `|` and `:`.

- **`\chat-export --json` writes the same export as a JSON document.**

  ```
  \chat-export --json                 the JSON of the session, on stdout
  \chat-export --json <path>          the JSON of the session, in a file
  \chat-export --json --buffer        the JSON of the buffer
  ```

  It is not the text with brackets around it.  The role, the content, the
  thinking and the tool calls are **fields**:

  ```json
  {
    "session": {
      "id": "sess-1",
      "name": "General Chat",
      "type": "general",
      "created_at": "2026-11-08T14:00:00",
      "updated_at": "2026-11-08T14:42:12"
    },
    "source": "stored",
    "message_count": 2,
    "size_bytes": 27,
    "tokens": 4,
    "tokens_estimated": false,
    "messages": [
      {
        "role": "user",
        "content": "first message",
        "thinking": null,
        "tool_calls": [],
        "metadata": {}
      }
    ]
  }
  ```

- **The document says the same things the text says.**  The session, the
  source, the count, the size and the tokens are all there — a consumer
  of the JSON learns what a reader of the text learns.  The size and the
  tokens are the ones of the **exported** messages, and `tokens_estimated`
  says whether the tokenizer was there to count them.

- **The source and the format are independent.**  `--buffer` chooses
  which half of the session is exported, `--json` chooses how it is
  written, and the two can be combined: `--buffer --json` is the buffer
  in JSON.  Each group takes one option, and two options of the same
  group are reported with the usage line.

- **The characters of the session survive.**  The JSON is written with
  `ensure_ascii=False`, so the text of a session is the text of a
  session — in Cyrillic, in Japanese, in emoji — and not a wall of
  `\uXXXX`.  The file is UTF-8, like the text export.

- **The tests** are in `chat_manager/tests/test_export.py` — the
  document, the fields of a message, the thinking, the tool calls, the
  characters, and the dispatch of the two groups of options.

  ```
  $ .venv/bin/python -m pytest chat_manager/tests/test_export.py -q
  65 passed
  ```

#### The content of a session, printed or written to a file

- **The operator had no way to keep a copy of a session.**  The request
  asked for it on 2026-11-08:

  > *"I want to have a command under 'chat' section to be able to print
  > current session content into stdout or file"*

  `\chat-info` told the operator how big the session was — how many
  messages, how many bytes, how many tokens — and not one word of *what*
  was in it.  A session that cannot be read cannot be kept, cannot be
  pasted into a bug report, and cannot be read by the person who was not
  there when it was made.

- **`\chat-export` prints the session, or writes it to a file.**

  ```
  \chat-export                 the content of the active session, on stdout
  \chat-export <path>          the content of the active session, in a file
  ```

  One command, one optional argument.  There is no format flag: the text
  is the text — the same rendering the log uses
  (`components/chat_message.to_string`), so a session reads the same
  everywhere it is shown.  A header names the session and carries its
  size, because an export that does not say where it came from is a
  mystery file.

- **The export can carry either half of the session, and the operator
  says which.**

  ```
  \chat-export                      the stored history — every message
  \chat-export --buffer             the buffered tail — what the model sees
  \chat-export --store              the stored history, said out loud
  \chat-export --buffer <path>      the buffered tail, in a file
  ```

  Two things are called "the session": the messages the session keeps —
  they grow with every turn and are never trimmed — and the tail of them
  that reaches the model.  The stored history is the default, because an
  export that silently dropped the older half of a conversation would be
  a trap.  The buffer is the other half, and it is worth having on its
  own: it is what the model was shown, and it is what a report about a
  runaway context needs to quote.

  The header of the export names the source — `Source: stored` or
  `Source: buffer` — so a file is never a mystery, and the size and the
  tokens in it are the ones of the **exported** messages, not of the
  session behind them.

- **The file is written as UTF-8 and overwritten** — an export is a copy
  of a session, not a log to append to.  `~` is expanded, a relative path
  is taken from the working directory of the agent, and a directory that
  does not exist is **not** created: the command says which directory is
  missing, and the operator decides.

- **The content of a session is arbitrary text, and Rich ate it.**  The
  result of a chat command was printed with markup:

  ```
  console.print(f"[cyan]{chat_response}[/cyan]")
  ```

  and the content of a session is what the operator typed and what the
  model answered.  Rich reads square brackets as markup, and the effect
  was never cosmetic:

  ```
  '[dim]text[/dim]'  ->  'text'           the text is eaten
  'a [b] c'          ->  'a  c'           the text is eaten
  '[/nope] broken'   ->  MarkupError      the REPL dies
  ```

  So the chat commands are printed **verbatim** now
  (`components/console_output.print_verbatim`): the markup is not
  interpreted, the text is not highlighted and it is not wrapped.  The
  colour is kept — the chat commands stay cyan.

- **The tests** are `chat_manager/tests/test_export.py` — the renderer,
  the command, the dispatch, and the export against the manager the agent
  really runs — and `tests/test_console_output.py`, where the closing tag
  that used to raise is a test now.

  ```
  $ .venv/bin/python -m pytest chat_manager/tests/test_export.py tests/test_console_output.py -q
  33 passed
  ```

- **The design** is in `investigate/chat-export/PROPOSAL.md`, and it says
  what is **not** in this change: no format flag, no export of another
  session, no new setting, and no change to the history itself.

- **The options are parsed by hand, and the path is kept verbatim.**  The
  options come first, and what is left is the path — so a path with a
  space in it survives.  An unknown option, the same option twice, and
  two sources at once are all reported with the usage line, not guessed
  at.

#### The agent loads skills on demand — and the prompt does not pay for them

- **The Agent Skills feature was measured before it was built, and the
  measurement changed the design.**  The obvious way to build it is
  *progressive disclosure*: the prompt carries a catalog of the names and
  the descriptions of the skills, the model asks for the body of the one
  it needs, and the body is loaded at that moment.

  On the window of the operator's model (8192 tokens) that catalog is not
  cheap:

  ```
  catalog of 20 skills          : 908 tokens   (45 tokens per skill)
  activation tool schema        : 175 tokens   (the names, as an enum)
  the fixed cost of the feature : 1083 tokens  16.5% of the prompt budget
  left for the conversation     : 2260 tokens  (it was 3343)
  ```

  **That cost is paid on every request**, whether the run touches a skill
  or not, and it grows by 45 tokens for every skill the operator writes.
  A third of the room the conversation had left was gone for a feature
  that most requests never use.

- **The catalog is fetched on demand instead.**  The prompt carries **one
  line** — and only when there is at least one skill — the activation
  tool takes a **free string** rather than an enum of the names, and the
  catalog comes back as a *tool result* when the model calls
  `list_skills`.

  The fixed cost of the feature is therefore **220 tokens, whatever the
  number of skills** (3.4% of the budget), and the conversation gets 3123
  tokens instead of 2260.  The measurement is in
  `investigate/agent-skills/`, and the probe that produces it is
  read-only: `investigate/agent-skills/probe_skill_costs.py`.

- **A tool result is the right place for the catalog.**  It costs the
  runs that ask for it, and it lands in the conversation, where the
  context guard drops it once it grows old — the guard already knows
  how to drop the oldest turns.

- **The body of a skill is cut to a token limit** (`skills.body_token_limit`,
  2000 by default), and the cut is marked, so that the model knows it is
  reading a part of the procedure and not all of it.

  The limit applies to the **result**, the marker included: the count of
  the result is not the sum of the counts of its parts — the seam between
  the body and the marker may merge two tokens into one.  This is the
  lesson of the context guard, applied to the skills.

- **A skill is a directory with a `SKILL.md` in it** — a frontmatter block
  (`name`, `description`) and the procedure in the body.  They live in
  `~/.config/torvalds/skills` (the skills of the operator) and in
  `<project>/skills` (the skills of the project); the skill of the
  project overrides the skill of the operator with the same name.

- **The feature costs nothing when it is not used.**  A machine without a
  skill gets **no tools at all** and nothing in the prompt.

- **The catalog can be put in the prompt after all** — with
  `skills.catalog_in_prompt = true`, in the compact form (one line per
  skill, 26 tokens per skill instead of the 45 of the XML shape).  It is
  off by default, because it is paid by every request.

- **The new settings** are `skills.enabled`, `skills.dirs`,
  `skills.catalog_in_prompt` and `skills.body_token_limit`, each with its
  environment variable (`TORVALDS_SKILLS_*`).

- **The tests guard the invariant** the whole change is about: the fixed
  cost of the feature is the same for one skill and for fifty.  A test
  that measures the rejected design sits next to it — a check that has
  never failed proves nothing.

  ```
  $ .venv/bin/python -m pytest tests/test_skills.py -q
  40 passed
  ```

- **The documentation** is `docs/skills.md` — how to write a skill, and
  what the settings do.

#### The size of the prompt is in the log

- **The operator could not see how big the context was.**  The request asked
  for it on 2026-11-04:

  > *"I need to see in the log the context size in tokens and size of
  > bytes.  So when request is made to LLM I want to see current context
  > size"*

  The agent sent the prompt to the model and said nothing about it.  A
  prompt that grows silently is a prompt that one day does not fit — and
  the overflow is reported by the model server, in its own words, long
  after the moment it could still be prevented.

  Every request to the model is now preceded by one line:

  ```
  Context: 12 messages, 1,200 tokens, 4.5 KB, 14.6% of the 8,192-token window
  ```

  The line carries the number of messages, the number of tokens, the size
  in bytes, and the share of the context window the prompt takes.

- **What is measured is what goes on the wire.**  The prompt is the chat
  memory plus the scratchpad of the run — the system prompt, the history
  of the session, the request of the user, and the turns the run produced
  (the assistant turns that asked for a tool, and the tool results that
  answered them).  The base class assembles it exactly that way, so the
  number in the log describes the request that follows it.

- **The tokens are counted with the tokenizer the chat memory itself
  uses**, so the number is the number the token limit is enforced with.
  The bytes are the UTF-8 bytes of the text of the prompt.

- **The tool schemas are counted separately.**  They travel with every
  request and they take up room in the context window, but they are not
  chat messages — folding them into the message count would hide where
  the prompt actually goes.

- **The line is written whether the context guard trimmed the prompt or
  not.**  The guard is opt-in (`--context-guard-on`), and the operator has
  to see the context grow *before* the guard is needed — that is what
  tells them when to turn it on.

- **The measurement never takes the agent down.**  A tokenizer that cannot
  be loaded degrades into an estimate (four characters per token), and the
  line says that the tokens are estimated; the bytes are always exact.
  The context window is read from the LLM directly, so the line never
  costs a round-trip to the model server.

- **The logging can be turned off**: `--no-context-log`, the setting
  `logging.context_size` in the configuration file, or the environment
  variable `TORVALDS_LOG_CONTEXT_SIZE`.

#### The configuration is changed from the menu

- **`\config <setting> <value>` writes into the configuration file.**
  The command showed the configuration; now it changes it.

  The file is **edited**, not rewritten: the comments of the operator,
  the order of the settings and everything that is not the setting stay
  exactly as they were.  A setting that is not in the file yet is added
  to its section, and a setting that is **commented out** — where the
  template leaves every one of them — is uncommented and written into.

  The value is coerced exactly as a value that was **read** is coerced,
  so the file can never carry a value the agent would refuse.  The write
  is **atomic** — the file is written beside the old one and moved over
  it — and it stays `0600`.

  `\config <setting>` shows one setting in detail: its value, where it
  came from, its default and how to change it.

  The file is read **once**, when the agent starts: the settings that
  were resolved at the start of the session apply on the **next start**.

#### `\chat-info` shows what the session holds

- **`\chat-info` described the session but never measured it.**  The
  command named the session — its name, its type, its key, when it was
  created — and said nothing about what was *in* it.  The operator had
  no way to see how much of the conversation the agent keeps, and how
  much of it the model actually receives.

  Three lines were added:

  ```
  Messages: 84
  Size:     61.3 KB
  Tokens:   ≈15,404 stored, ≈4,980 in the buffer (limit 5,000)
  ```

  The size is the size of the text of the messages — in bytes below a
  kilobyte, in kilobytes below a megabyte, in megabytes above that.

  The two token counts are not the same number, and the difference is
  the point.  The **stored** history grows with every turn — the agent
  never trims it — while the **buffer** keeps only the tail that fits
  into the `chat_token_limit` of the user.  A session can hold 15,404
  tokens and still send 4,980 of them to the model, and the operator
  could not see that before.

  The tokens are counted with the tokenizer the memory buffer itself
  uses, so the numbers are the numbers the limit is enforced with.  That
  tokenizer counts the tokens of one model family; for the local models
  the agent usually talks to it is an estimate — the `≈` says so.  When
  no tokenizer can be loaded at all, the count falls back to an estimate
  of four characters per token, and the line says that it is estimated.

  The multi-window console shows the same three lines, as rows of the
  same table: both views are formatted by the same helpers, so they
  cannot drift apart.  A session that cannot be measured is still
  described — the measurement is never worth losing the session over.

#### The project carries skills of its own

- **A feature that ships with nothing to load is a feature that cannot be
  tried out.**  The skills of this project now live in `assets/skills/`,
  next to the code they describe:

  | skill | what it is for |
  |---|---|
  | `run-tests` | how to run the suite, and how to read a run that ends in "39 failed" |
  | `release` | the release checklist, and the two files that declare the version |
  | `investigate` | the shape of an investigation folder, and the rule that the probe is read-only |
  | `add-toolkit` | the layout of a toolkit, and the four steps nobody skips |

  They are found by the **assets** of the agent — the lowest priority of
  the roots — so they are loaded wherever the agent works.

- **Each of them carries a fact that is easy to get wrong.**  The suite of
  this project does not pass — it carries 40 known failures — and a run that
  ends in "39 failed" is the normal state of the repository, not a
  regression.  The version of a release is *read* from two declarations
  (`deploy/deploy-torvalds.sh` and `project_manager/__init__.py`), not
  chosen.  The tests of a new toolkit are invisible to the CI gate until
  their directory is added to `testpaths` in `pytest.ini`.  A probe that
  changes something cannot be run twice.

- **The skills are guarded by a test.**  The feature skips a skill that
  cannot be read, and a skill without a name is skipped too — the right
  behaviour for a skill the operator writes on the machine, but it makes a
  broken skill in the **repository** invisible: nothing fails, nothing
  warns, and the procedure is simply never loaded.

  `tests/test_project_skills.py` is the eyes for that case.  It checks that
  every skill is found, that each one has a name and a description, that the
  description says *when* the skill is worth loading, that the body fits
  into the limit the feature cuts it to, and that no skill carries the path
  of a home directory.

#### The process of a change is a skill of its own

- **The project carried the *parts* of the work, and not the *work*.**
  `run-tests`, `release`, `investigate` and `add-toolkit` are procedures
  that each cover one part of a change — and nothing carried the order
  those parts happen in, the branch they happen on, or the approvals that
  stand between them.  The agent knew *how* to run the gate and not
  *when*, and the rules that govern a change — the approval, the
  destructive operations, the privacy of the operator — lived in
  `DEVELOPMENT_RULES.md`, which is read by hand.

- **`develop` is that procedure.**  It is the order of a change, from the
  request to the pull request:

  | step | what it holds |
  |---|---|
  | 1 | the contract — `DEVELOPMENT_RULES.md` is read first |
  | 2 | understand before changing — `investigate`, and its read-only probe |
  | 3 | the branch — `feature/<name>`, off `master` |
  | 4 | the smallest change that answers the request, with a test that fails without it |
  | 5 | the gate — `new failures` must be `0` |
  | 6 | the changelog — what changed, and why |
  | 7 | the documentation — the docs follow the code |
  | 8 | the diff, and the approval for the commit |
  | 9 | the push, the private-path check, and the pull request |

- **It repeats nothing.**  The procedures stay in the skills that carry
  them; `develop` names them and puts them in order.  A skill that copies
  a procedure is a skill that drifts from it.

- **The rules are in it, and not only in the file.**  The approval per
  action, the confirmation of a destructive operation, the privacy of the
  home folder of the operator and the timeout contract are named at the
  step where they apply — a rule that is read at the moment it is needed
  is a rule that is followed.

- **The tests guard it.**  `tests/test_project_skills.py` checks that the
  description says *when* the skill is worth loading, that the body fits
  into the limit the feature cuts it to, and that no skill carries the
  path of a home directory.  The body of `develop` takes **926 tokens**,
  and the catalog of the five skills takes **209**.

#### The failure that comes in the body of a 200 is measured

- **The model server carried a failure in the body of a successful
  response**, and the request was not sent again.  The run ended there,
  the session was torn down, and the work that was in progress went with
  it.  The issue is
  [#127](https://github.com/KostiantynBushko/agent-torvalds/issues/127);
  the first occurrence of the same failure is
  [#85](https://github.com/KostiantynBushko/agent-torvalds/issues/85).

- **What is wrong** — `is_transient()` decides on the status, and a
  failure that came in the body of a 200 carries **no status at all**:
  the Ollama client raises the error of the body with the status it
  defaults to, `-1`, and `status_code_of()` reads a status only when it
  is a positive number.  So the agent sees no status, and the request is
  not sent again.  The same fault delivered as a status **is** sent
  again, and the run answers — the only difference between the two is
  the way the server carried the failure.

- **What was measured** — the probe is read-only and talks to no server:
  the model server is replaced by a fake client that fails the way the
  real one failed.  For the failure of the body of a 200 the probe counts
  **1** request sent and no answer; for the same fault delivered as a
  status it counts **2** requests and an answer.

- **The rule of the retry does not read the body** — and the body is the
  only witness that says where the fault was.  *"model requires more
  system memory"* is a condition of a local model, and it is said again
  in exactly the same words on the next attempt; *"Internal Server
  Error"* is a fault of the server, and it was on the other side of the
  internet — the message the operator was told named the local server
  instead.  The two failures are told apart by nothing, and the text of
  the body is thrown away.

- **The change is not made here** — the rule has to read the body, the
  message has to name the backend that failed, and the tests have to
  hold both: the body error of the upstream is sent again, and the body
  error of a local model is not.  The fix belongs on a branch of its
  own, with its own tests; this branch carries the evidence and the
  probe.

- **The evidence** —
  `investigate/ollama-body-error-retry/INVESTIGATION_REPORT.md`, and the
  probe `investigate/ollama-body-error-retry/probe_body_error_retry.py`.

### Changed

#### The timestamp of the log is ISO 8601, with the offset

- **The timestamp of the log carried no offset.**  The format of the log
  was the default of the standard library, `%(asctime)s`, and the default
  writes the local time of the machine without saying which zone it is in.
  The same instant was three different strings on three machines, and the
  hour that happens twice a year — when the clocks go back — was written
  **twice with the same string**, an hour apart.

- **The timestamp is ISO 8601 now, with the offset:**

  ```
  2026-12-05T23:40:45+0200 [INFO] components.file_logging: the log file was rotated
  ```

  It costs **one byte more per line** — 25 against 24 — and it is **not
  slower**: 1.67 µs per record against 1.86 µs.

- **The operator chooses the way it is written.**  The format was the
  only part of the log line that could not be touched; it is a setting of
  the `[logging]` section now, with the environment variable
  `TORVALDS_LOG_TIMESTAMP` and the flag `--log-timestamp`:

  | value | the timestamp |
  |---|---|
  | `local` | `2026-12-05T23:40:45+0200` — the default |
  | `utc` | `2026-12-05T21:40:45Z` |
  | `epoch` | `1796506845.028658` |
  | `none` | no timestamp at all |

  A value that is not one of the four **degrades** to `local` and says so
  in the log: the timestamp is how the log *looks*, and a log that does
  not look the way the operator asked for is better than an agent that
  does not start.

- **The evidence:** `investigate/log-timestamp/` — the report and the
  probe.

#### The pane of the processes is called *Processes Monitoring*

- **The operator asked on 2026-12-03** for the name of the pane to be
  simple: the *Agent Processes & Cost* pane is the *Processes Monitoring*
  pane now, and the word *Cost* is gone from it.

- **The name is one name.**  `PANEL_TITLE` in
  `components/tui/process_view.py` is the name of the pane, and the
  message of the toggle reads the constant instead of writing the name
  a second time.  The name in the help, in the description of the
  setting and in the documentation follows it.

#### The skills of the agent are assets, and the folder of the project is local

- **The operator said on 2026-12-01** that the folder of the skills of a
  project and the folder of the skills of this repository were in each
  other's way:

  > *we agree that the project may have a skils folder where agent can found
  > a user added skils, this folder is probably must be added under gitignor,
  > but to develop an agent-torvald project we cannot use this rool since the
  > agnet-torvald has skills folder under it's root directory, so my proposal
  > is to move skils/ folder under some different path, let say assets or
  > something like this.  […]  The agent must be able to copy skill from its
  > assets folder into project skills folder on demand or user can copy any
  > third-party skill into this folder.  THe agnet on start-up must create this
  > folder under ptroject root path, this must be dome by project-manager.*

- **The conflict was real.**  The procedures of a project live in the
  `skills` folder under the root of the project, and that folder is
  **local** — it holds what the operator and the agent write on this
  machine, and it is never published.  The rule that keeps it out of git
  cannot hold for a repository that **tracks** that folder, and this
  repository tracked it: the skills that ship with the agent were the
  ones that could not be local.

- **The two folders are separate now.**

  | folder | what it holds | tracked? |
  |---|---|---|
  | `assets/skills/` | the procedures that **ship with the agent** — `develop`, `run-tests`, `release`, `investigate`, `add-toolkit` | **yes** — they are a part of the product |
  | `<project>/skills/` | the procedures of **this** project | **no** — the folder is local |

  The agent is therefore developed with itself: the folder of the project
  of this repository is gitignored, and the skills that ship with the
  agent are read from the assets.

- **The roots carry the priority, and the assets come first.**

  | root | what it holds |
  |---|---|
  | `<agent>/assets/skills` | the skills that ship with the agent |
  | `~/.config/torvalds/skills` | the skills of the operator |
  | the roots of `skills.dirs` | packs of skills from elsewhere |
  | `<project>/skills` | the skills of the project — **they win** |

- **The agent copies a skill into the project.**  The third tool of the
  feature — `install_skill` — writes a skill into the `skills` folder of
  the project, and the copy wins over the one it was copied from:

  ```
  >>> install_skill(name="develop")
  The skill 'develop' was copied into the project, under 'skills/develop'.
  It wins over the one it was copied from.
  ```

  The **source** of the copy is looked for outside the project — in the
  assets, in the skills of the operator, or in a pack that comes from
  elsewhere — because the copy that is in the project wins, and the copy
  of a copy is no copy at all.  A skill that is already in the project is
  not written again, unless the copy is asked for with `overwrite`.

- **The project manager creates the folder, and keeps it local.**  The
  `skills` folder of the project is created at the start-up of the agent,
  and the rule that keeps it out of git is written into the `.gitignore`
  of the project — unless the repository **tracks** that folder, which is
  the case of a third-party repository that ships procedures of its own.
  A repository that owns the folder keeps it.

- **The cost of the feature grew, and it is measured.**  The third tool
  is a schema that is sent with every request: the fixed cost of the
  feature is **385 tokens** instead of 220 — 5.9% of the budget of an
  8192-token window, and it does not grow with the number of skills.
  The probe that prints the number is
  `investigate/agent-skills/probe_skill_costs.py`.

- **The tests guard it.**  `tests/test_skills.py` covers the roots, the
  finder that looks outside the project, the copy, and the tool that
  makes it; `tests/test_project_skills_dir.py` covers the folder of the
  project, the rule that keeps it out of git, and the repository that
  keeps its own folder; `tests/test_project_skills.py` follows the
  skills to their new place under the assets.

#### The skills of the project travel

- **The operator said on 2026-11-30** that the skills of the project are
  too coupled to the project, and that they have to travel:

  > *ok let's keep current skils jst make them less coupled and less
  > related to the agent torvald project but I need you to remenmber and
  > take it into consideration that skils maybe loaded from third party
  > repo and the agnet on start-up must look for skils/ folder under
  > project path and use it as a priority for the particular project*

  The direction came from the idea that a skill belongs to a **kind** of
  project rather than to one project: the skills are kept, and they are
  made to hold for every project of their kind.

- **The skills of this repository named the files of this repository.**
  The gate script, the baseline of the suite and the nine files the
  failures sat in, the two files that declare the version, the layout of
  a toolkit, the script that checks for user paths — thirty-five names
  that do not exist in the next project.  An agent that loaded such a
  skill there was left with a name it could not resolve.

- **What a skill names now is a convention, or a place to look.**  A
  `CHANGELOG.md` is a convention and it is named; the gate of a project
  is not, and the skill says *where to look* — the workflow files, the
  task file, the scripts folder — and the agent reads the name from the
  project it works in.  The order of the work, the shape of a release,
  the four obligations of a toolkit: all of it holds in the next project,
  because none of it assumed this one.

- **The check is a script, and it can fail.**  `scripts/check_skill_portability.py`
  reads the tracked files of the repository and reports every skill that
  names one of them.  It found thirty-five findings in the skills as they
  were, and none in the skills as they are now.  A third-party
  repository can run the same script on the skills it ships:

  ```bash
  python scripts/check_skill_portability.py /path/to/other/project
  ```

- **The tests are the eyes.**  `tests/test_project_skills.py` runs the
  check over `skills/`, and it checks that the check can fail: a skill
  that names a file of the repository has to be caught, or the rule is a
  sentence in a document.

#### The skills of the project win over the skills of the operator

- **The folder of the project is looked for at start-up, and it wins.**
  The agent looks for a `skills` folder **under the path of the project it
  works in**, and the procedures it holds override the ones of the
  operator that carry the same name.  The rule is the same for every
  project, so a **third-party** repository brings its own procedures and
  they are found.

- **The option `skills.dirs` adds roots; it never removes one.**  Before
  this change it *replaced* the roots, so a setting written for a pack of
  skills from elsewhere silently dropped the folder of the project.  The
  roots are now read in the order of their priority: the skills of the
  operator, then the packs, then **the project**.

- **The path of the project is an input, not a coincidence.**  The
  orchestrators take the path of the project they work in and hand it to
  the skills, instead of relying on the directory the agent happens to
  run in.

- **The multi-window TUI holds the same rule, and it needed nothing of
  its own.**  The TUI is the second way the agent is started, and a TUI
  that did not hand the path over would have loaded the skills of the
  directory it happens to run in.  It hands the path over — and the
  discovery, the priority of the roots and the source of a loaded skill
  all live in the shared library, which the two orchestrators call the
  same way.  There was no screen to add, no pane and no hotkey: the
  rule is a rule of the **agent**, and the TUI is an agent.

- **The documentation says what the option does.**  `docs/skills.md` —
  the option **adds** roots and never removes one, so the recipe that
  said *look in my own folder only* was a lie and is gone.  Among the
  packs the last one wins; the skills of the project win over every
  pack.

- **The tests:** `tests/test_skills.py` — the order of the roots, the
  setting that adds and the one that never removes, and the skills of a
  third-party project overriding the ones of the operator.
  `tests/test_multi_window_parity.py` — both orchestrators hand the path
  of the project to the skills, and the TUI is the one that is watched:
  the check names the TUI when it drops the path.

#### The develop skill names no other skill

- **The operator said on 2026-11-30** that the skills of the project are
  coupled to the project in the wrong direction, and that the coupling must
  run the other way round:

  > *in develop skill I see a couple evidence it is coupled with the current
  > project, first of all in this skill I see mantioned another skils like
  > add-toolkit or investigate, from my opinion this should not be a case,
  > maximum allowed couplinh can be following: we can mention develop skil
  > in the add-toolkit or investigate but not vice-versa*

- **The coupling was one-way, and it was the wrong way round.**  `develop`
  named the four other skills of the project — `investigate`, `run-tests`,
  `add-toolkit` and `release` — in three places, and not one of the four
  named `develop`.  The one skill that was written to travel was the one
  that pointed at the skills of this repository.

- **A skill that names a skill of the project cannot leave that project.**
  `develop` is the order of a change in *any* software project — its own
  text says so — and the procedures it pointed at were the facts of this
  repository: the forty known failures of the suite, the two files that
  declare the version, the layout of a toolkit.  In another project the
  skill told the agent to load a procedure that was not there.

- **The names are gone, and the order of the work is not.**  The three
  places that named another skill name the **tools** now — `list_skills`
  and `activate_skill` — and the skill that covers the task: the catalog
  is fetched on demand, and the agent reads the description of a skill
  before it loads it.  The step says what the procedure is for; the skill
  that carries it says how it is done.

- **The rule is checked by a test.**  `tests/test_project_skills.py` holds
  every name that a skill of the project carries to a **portable** one —
  the coupling runs from the specific to the general.  The test failed
  before the change: the body of `develop` named four skills of the
  project, and the failure named every one of them.

- **The documentation says the rule.**  `docs/skills.md` names the two
  kinds of skill of the project, and the direction of the coupling.

#### The rules file carries no history of itself

- **The operator said on 2026-11-25** that the development rules must not
  keep a history of the changes to the rules: the history of the work is
  only in `CHANGELOG.md`.

- **The rules file had become a changelog of itself.**  The note at the top
  carried a date and a paragraph of what the last change to the rules had
  been — *"Last updated: 2026-11-23 — the rules are written for the working
  copy…"* — and it was rewritten on every change to the rules: four
  times since the file was written, the last of them on 2026-11-25.

- **It contradicted the rule of the same file.**  Rule 6 says that the
  history of the work "is in `CHANGELOG.md` and in the `investigate/` folder.
  It is not repeated here" — and the note at the top was the history,
  repeated.

- **It was already wrong.**  The paragraph about the rule of the privacy
  spoke of "Rule 6 … and Rule 8" — numbers of rules that are not in the file
  any more; the rule is Rule 7.  A reader of the rules met a history it
  could not check, about rules that were not there.

- **The note is gone, and the rule says so.**  The file opens with what it
  is and what it is for, and nothing else.  Rule 6 now says that the file
  carries no history of itself: no date, no *last updated* note, no note
  about what a change to the rules changed.  The rule of the branch, and
  the rule of the privacy, are the rules themselves — they were never
  in the note.

- **The description of the file in the wiki followed.**  `wiki/Contributing.md`
  called it "the development workflow and its history"; it is now "the
  rules of a change to the codebase".  The wiki is a repository of its own:
  the line is changed there, on its own branch, and the pointer to it is
  moved here.

#### A branch is created only with the approval of the operator

- **The operator asked on 2026-11-25** for the development rules to say
  that the agent never creates a new branch without the explicit approval
  of the operator.

- **The branch was a step of the work that the agent took on its own.**
  Rule 1 said that the change is made "on a branch of its own", and the
  procedure of the `develop` skill carried `git checkout -b
  feature/<name> <base-branch>` as a step to run.  The name of the branch
  and the branch it started from were the agent's choice, and the
  operator heard about them afterwards.

- **The rule is written in Rule 1**, where the branch is described: the
  agent asks — the name of the branch and the base — and it waits for the
  answer.  A question that timed out is **not** an approval, and the
  agent says so.  The rule covers every way a branch comes into being:
  the shell, the `git_branch_create` tool of the git toolkit, and the
  release branch of the `release` skill.

- **The procedure follows the rule.**  The third step of the `develop`
  skill asks first, and the list of the rules that hold at every step
  carries the approval of the branch next to the approval of the commit.

#### A payload is measured, and never printed

- **The operator asked on 2026-11-23** for the arguments of every tool
  call to be on the screen of the *Workflow & Tool Progress* pane — and
  read the answer, and found that the second half of it was too much:

  > *not every tool must show everything it takes as an argument, for
  > example write_file, it would be nice to see the path to the file
  > but I'm not sure it is ok to print the content it writes*

- **The pane knows two kinds of argument now.**  A **target** — a path, a
  name, a flag, the command of the shell — is shown **whole**: it is
  where the work happens, and the operator reads it at a glance.  A
  **payload** — the body of a file, the message of a commit, the rows of
  a table, the environment of a command, a password — is **measured**,
  and never printed:

  ```
  │  ⠋ write_file (0.0s)              │
  │    └ path=/tmp/notes.md           │
  │      content=300 lines, 2.5 KB    │
  ```

- **A payload is where the secrets are, and where the bulk is.**  A key
  that is written in a file was on the screen of the pane with the text
  of the file, and a file of three hundred lines took eight lines of the
  pane away from the log of everything else.  Nothing is lost: the
  payload is at the **path** that is shown beside it, and the agent
  says what it wrote in the document pane.  The measure is honest in the
  way the marker of a folded value is honest, and it is more exact than
  the marker: the operator knows how many lines there are and how big
  they are, and not only that there is more.

- **The command of the shell is not a payload.**  It is the act, and the
  operator has to see every character of what runs.  A secret that is
  carried *inside* a command is on the screen, and the pane does not
  hide that, and it does not pretend otherwise.

- **The names of the payloads are the names the tools use** — taken from
  the toolkits themselves — and the list is the contract between the
  tools and the pane: `content`, `message`, `body`, `comment`,
  `commit_message`, `data`, `env_vars`, `text`, `password`,
  `sudo_password`, `payload`.

- **The evidence:** `tests/test_tui_tool_arguments.py` — 41 tests — and
  `investigate/tui-tool-arguments/probe_tool_arguments.py`, which drives
  the real panel from the real state.  The rule was broken on purpose —
  the payload is printed again — and the check and the tests fail, while
  the other checks keep passing.  The gate of the repository stays
  green: 40 known failures, 0 new, 0 fixed.

#### The body of a tool is measured, and never printed

- **The rule was read against the toolkits, and three bodies were still
  printed.**  The list of the payload names was written from the tools
  of the agent, and it was read again on 2026-11-24 against the
  toolkits themselves — `db-toolkit`, `xlsx-toolkit`,
  `data-analysis-toolkit`, `git-toolkit`, `MikroTik-RouterOS`,
  `shodan-toolkit` — and three arguments carry a body under a name that
  says nothing of it:

  | name | the body | the tool |
  |---|---|---|
  | `value` | the content of a cell of a table | `xlsx-toolkit.set_cell_value` |
  | `description` | the text of an entry of a changelog | `git-toolkit.git_update_changelog` |
  | `condition` | the condition of a filter of a table | `data-analysis-toolkit.filter_data` |

  The three are **measured** now, the way the body of a file is
  measured:

  ```
  │  ⠋ set_cell_value (0.0s)            │
  │    └ path=/tmp/book.xlsx             │
  │      cell=B7                         │
  │      value=1 line, 15 B              │
  ```

- **The query of the database is not measured.**  The SQL is the act,
  the way the command of the shell is the act, and it is shown whole —
  the operator has to see what ran.  A literal inside it — an address,
  the number of a card — is on the screen with it, and the pane does
  not pretend otherwise.

- **A value the pane does not know is measured too.**  The arguments of
  a call come from the model, and they are JSON: a text, a number, a
  flag, a list, a mapping.  A value of another kind — a table, an
  object of a toolkit — was printed as it is, and a table of rows was
  on the screen with its rows.  The pane does not know what is inside
  such a value, and it says so: the **kind** of it and how much of it
  there is — `Table, 294 items`.

- **The evidence:** `tests/test_tui_tool_arguments.py` — 49 tests — and
  `investigate/tui-tool-arguments/probe_tool_arguments.py` — 9 checks.
  The rule was broken on purpose — the name `value` was taken off the
  list of the payloads, and the opaque value was printed again — and
  the two new checks fail, while the other checks keep passing.  The
  gate of the repository stays green: 40 known failures, 0 new, 0
  fixed.

#### The system prompt is written down once, and both agents read it

- **The multi-window agent told the model about the rule of the user path
  only half of the time.**  The template of the system prompt lived in
  each orchestrator, and the two copies drifted: the rule about the user
  path of the machine was added to the classic agent
  (`agent-torvalds.py`) and not to the multi-window one
  (`agent-torvalds-mw.py`).  The fallback of the multi-window agent —
  the path the operator takes with `--no-prompt-injection` — told the
  model nothing about it.  The operator found the difference on
  2026-11-23.

- **The template is in one file now** — `components/system_prompt.py` —
  and both orchestrators import it.  It is the **same object**, not two
  equal copies: `SYSTEM_PROMPT_TEMPLATE` is read by `agent-torvalds.py`
  and by `agent-torvalds-mw.py`.

- **The runtime prompt injection reads it as well.**
  `project_manager/prompt_engine.py` carried its own copy of the dynamic
  template; it reads `DYNAMIC_SYSTEM_PROMPT_TEMPLATE` from the shared
  module now.

- **The rule about the user path is written down once.**  The sentence
  was in the static template and in the dynamic one; it is
  `RULE_USER_PATH` in the shared module now, and both templates carry
  it.  The text of the templates did not change: the module was moved,
  not rewritten.

- **The evidence:** `tests/test_system_prompt_shared.py` — the two
  orchestrators read the same object, the rule is in the template both
  of them fall back to, the two fallbacks are the same text, and no file
  of the source defines a prompt template of its own.  The check was
  proved against a deliberate copy: it caught it.

#### The import of one module of the agent does not cost a second

- **A program that wanted one small module of the TUI paid for the whole
  of llama_index.**  The reader of the terminal —
  `components/tui/input_reader.py`, which needs nothing but the standard
  library — cost **0.976 s** to import: **81 %** of the 1.2 s that the
  helper of the multiline input test has for the reader to reach the
  terminal before the keys are typed.

- **The packages of the agent imported everything they had.**  The import
  tree says it: `components.tui.input_reader` → `components.tui` →
  `components` → `components.event_consumer` → `llama_index.core.workflow`.
  The package of the components imported all five of its modules when it
  was imported, and one of them carries the workflow engine of
  llama_index — so *every* import of *any* module of the agent paid that
  price.

- **The modules are imported when a name of them is asked for now.**
  `components/__init__.py` and `components/tui/__init__.py` carry a map
  of the name to the module that holds it, and the `__getattr__` of a
  module (PEP 562) imports that module when the name is asked for.  The
  reader of the terminal costs **0.025 s** now — **2.1 %** of the budget
  — and the margin of the test grows from **0.226 s** to **1.180 s**.

- **The public API of the packages did not change.**  Both `__all__`
  lists are byte-identical to the ones of `master`, and every name in
  them resolves to the very same object the submodule carries.

- **The evidence:** `investigate/import-cost-of-the-components/` — the
  report, and `probe_import_cost.py`, which measures every import in a
  fresh interpreter and prints the import tree.  The gate of the
  repository stays green: 40 known failures, 0 new, 0 fixed.

#### The telemetry pane carries the icon of the progress pane

- **The operator asked for it on 2026-11-19**, after the icons of the
  panes were put back:

  > *set this icon ⚡ as it is done in "Workflow & Tool Progress"
  > widget*

- **The telemetry pane carries the high voltage sign U+26A1 now**, the
  icon of the progress pane: `⚡ Agent Telemetry & State` and `⚡
  Workflow & Tool Progress`.  The information sign was the one icon of
  the console that could break the frame of a panel, and it is gone
  from the sidebar.

- **What the icon costs, measured.**  The width of the icon has to be
  the same for Rich and for the terminal, or the frame of the panel
  breaks.  The information sign — the icon the telemetry pane carried
  before it carried the high voltage sign — is the sign that needs
  care: Rich counts it with the variation selector U+FE0F two cells
  wide — the selector asks for the emoji presentation and Rich gives
  it — while a terminal without an emoji font draws the sign one cell
  wide.  The sign is written **without** the selector: it is one cell
  wide for Rich and for every terminal, and the corner of the top
  border sits on the edge of the panel in every one of them.  The
  glyph the operator sees does not change — a terminal that draws the
  sign one cell wide draws the same glyph with and without the
  selector.  The high voltage sign that the panes of the sidebar carry
  now is a wide character and needs no such care: it is two cells wide
  for Rich and for every terminal.

- **The title of the telemetry pane is one cell wider than it was**:
  twenty-six cells against twenty-four.  The sidebar is 35% of the
  terminal and grows one cell every third column: the title of the
  telemetry pane is whole from eighty-six columns on — three columns
  of the terminal later than before — and the title of the progress
  pane, one cell longer, from eighty-nine columns on.  Below that the
  title is cut at the right, and the icon, which is the first thing in
  the title, is never the part that is cut.

- **The two panes carry the same icon.**  That is what the operator
  asked for; the name of the pane — the name is what tells the two
  panes apart — stands right next to the icon.

- **The width of the title is pinned by a test.**
  `tests/test_tui_panel_border.py` renders the panels at every width
  and asserts that the title of the telemetry pane carries the high
  voltage sign, that the title is as wide for Rich as for the
  terminal, that the icon is never the part of the title that is cut,
  and that the title of each pane is whole from the width of the
  terminal on.  The rows of the two panes of the sidebar are told
  apart by the name of the pane and not by the icon: both panes carry
  the same icon now.

#### The panel says what the number is

- **The operator looked at the panel and could not tell what it
  measured.**  On 2026-11-14:

  > *"it is not clear from the panel what current prompt size is, in the
  > Telemetry window currently I see 41,834 tok (77.0% of 54K)"*

  The number was on the screen and it was the right number — but the row
  was called **Context**, and *context* is what the **window** of the
  model is called.  Two numbers stood side by side, "41,834 tok" and
  "54K", and the row did not say which of them was the size of the
  prompt that goes to the model.

- **The row is called `Prompt` now, and the share names the window:**

  ```
  Prompt │ 41,834 tok (77.5% of 54K window)
         │ 75 msgs · 155.6 KB
  ```

  The name of the thing is the name of the measurement.  "77.0% of 54K"
  left the reader to work out that the 54K are the window of the model;
  the readout says it.  There is no article in front of the number —
  "a 8K window" is wrong.

- **Only the wording moved.**  The number is still the measurement of
  `measure_context()`, the same one the log line carries, and the panel
  is still where the operator sees it.  The share is still coloured by
  the same thresholds; only the percentage carries the colour now, and
  the words around it are the plain text of the panel.

- **The panel did not grow.**  It was measured at the width of the
  sidebar of a 120-column terminal (42 characters): 13 lines before,
  13 lines after.  The same at 100 columns (15 lines) and at 80
  columns (18 lines, cropped by the pane as before).  At 160 columns it
  takes one line more — 13 against 12 — and the telemetry pane has 22
  lines there.

- **The design is in `investigate/tui-context-readout/`.**

#### The develop skill is software development — the "self development" is gone

- **The statements that framed the work as the agent developing *itself*
  are removed.**  `DEVELOPMENT_RULES.md` announced that the
  *self-development clone* was gone, `README.md` called the rules "how
  the agent modifies its own code", `wiki/Contributing.md` called the
  workflow "the agent's own development workflow", and `.gitignore`
  carried the entry of the retired clone.  The workflow they described is
  retired, and the words outlived it — they described a workflow that
  does not exist, and they described the develop skill as something other
  than what it is.

- **The develop skill is the procedure for any software development.**
  Its description said "carry a change through *this project*"; it now
  says "carry a change through *a software project*".  The body says which
  of the names belong to this repository — `DEVELOPMENT_RULES.md`,
  `scripts/ci_test_gate.py`, `investigate/<topic>/` — and which are the
  steps of every project: read the contract, understand the thing before
  changing it, branch, implement the smallest change, pass the gate,
  write the changelog, write the documentation, show the diff and ask,
  push and open the pull request.

- **The rules read as the rules of a change.**  `DEVELOPMENT_RULES.md`
  governs "how a change to this codebase is made — by the operator, or by
  the agent working in it", rule 1 is "the work happens in the working
  copy", and the note at the top carries the date of the rewrite instead
  of the history of the clone.

#### The tokenizer of the agent lives in one place now

- **The tokenizer is one thing, and it was reached in four ways.**  The
  context guard had the canonical one; the skills had a wrapper around
  it; the agent had a cached one that remembered its failure; the chat
  history had one that loaded it straight from LlamaIndex — and the
  "four characters per token" estimate was written out in three of those
  places.  Two copies of one rule are two rules that can drift apart.

  `components/tokens.py` holds them now, as free functions:

  ```
  load_tokenizer()    the tokenizer of the agent; it raises
  get_tokenizer()     the same tokenizer, but None instead of an exception
  estimate_tokens()   the estimate: four characters per token
  count_tokens_of()   the count of a text, with the estimate as the fallback
  ```

- **The numbers did not move.**  It is the same tokenizer — the one the
  chat memory uses, so the accounting is the one the chat-token limit is
  enforced with — and the same estimate.  The measurement of the skills
  feature still reads 908 tokens for a catalog of twenty skills and 16.5%
  of the prompt budget, and the report of the context loop still reads
  3211 tokens of tool schemas.

- **A tokenizer that cannot be loaded is still not worth losing a run
  over.**  The callers that can live without one ask for the safe
  `get_tokenizer()` and measure with the estimate; the callers that
  cannot — the context guard, which has to fit the prompt to the window
  of the model — ask for the raw `load_tokenizer()` and are told when it
  is not there.

### Fixed

#### Hiding both panes of the sidebar crashed the TUI

- **The operator reported on 2026-11-23** that the TUI died when both
  panes of the sidebar were hidden:

  > *it happens when we hide both "Agent Telemetry & State" and "Workflow
  > & Tool Progress" or vice versa*

  with the stack of the crash:

  ```
    File ".../rich/console.py", line 1339, in render
      for render_output in iter_render:
    File ".../rich/layout.py", line 401, in __rich_console__
      render_map = self.render(console, options.update_dimensions(width, height))
    File ".../rich/console.py", line 240, in update_dimensions
      options = self.copy()
  RecursionError: maximum recursion depth exceeded
  ```

- **The cause.**  Rich walks the **visible** children of a partition, and
  a partition with no visible child is a partition without a content of
  its own: Rich draws it as *itself*.  The sidebar has two children —
  the progress pane and the telemetry pane — and the operator had hidden
  both of them, so the sidebar was a leaf whose content was the sidebar
  itself.  The layout drew the sidebar, the sidebar drew the layout, and
  the drawing never ended.

  The rule the layout has to keep is:

  > A partition that is **drawn** and has **children** must have at least
  > one **visible** child.

- **The fix.**  The sidebar leaves the layout together with its last
  pane: `apply_pane_visibility()` in `components/tui/layout_manager.py`
  hides the two panes as they always did, and hides the sidebar with the
  last of them.  **The document pane takes the whole of the body** — 120
  cells of a terminal of 120 cells, instead of the 78 it takes while the
  sidebar is there.  The panes come back with the same keys, in the
  place they were, and the rule is applied from the state on every frame,
  so it is idempotent and it survives a resize.

- **The evidence:** `tests/test_tui_hidden_panes.py` — the layout is
  drawn with every pane of the sidebar hidden, the sidebar leaves the
  layout with its last pane, the pane that is left takes the whole of
  the sidebar, **no drawn partition has children that are all hidden**,
  and the application survives the two keys in any order.  The report and
  the probe are in `investigate/tui-hidden-panes/`.  The gate of the
  repository stays green: the known failures stay known, and no new one
  comes.

- **The operator confirmed it in the running application.**  On 2026-11-23,
  with the fix on the branch: *ok looks like the Ctrl+P and Ctrl+T work*.
  The two keys hide the panes of the sidebar and bring them back, and the
  TUI does not fall over when the last of the two is hidden.

#### The recent tool tasks are shown upside down, and the task that runs now is pinned on top

- **The operator asked on 2026-11-22**:

  > *please make sure the tool task grow down so that current executed
  > is always on top of the window*

  and again, later on the same day, with the words that say what the list
  > is:

  > *the Recent Tool Task must be shown in the upside-down, so data
  > structure that shows recent tool task must be stack and the current
  > executed command must be on top of the window the previous task must
  > be below currently runned task and so on*

  Three things are asked for at once: the recent tool tasks are shown
  **upside down**, the structure that carries them is a **stack**, and the
  task that **runs now is always on top of the window**, with the task
  that ran before it right below it.

- **What the pane was.**  The list of the tasks that are done was a
  **log**: the oldest completion first, the newest at the bottom, and the
  window of the pane stuck to the tail of that log.  The task that ran
  **before** the current one was at the **bottom** of the pane — at the
  far end of the window, and not below the command that runs.  The
  operator had to look at the bottom of the pane to find out what ran
  before the command that runs now.

- **The structure is a stack now.**  `TaskStack` in
  `components/tui/state_bridge.py` carries the tasks of the run: the
  newest is on the top, a task that is done is **pushed** on the top of
  it, and the tasks that were done before it go down.  The view does not
  sort the list again — the structure carries the order.

- **The task that runs now is pinned.**  It is drawn **above** the window
  of the pane, outside it, and the history that the operator scrolls
  cannot take it away.  The pane does not carry it twice.

- **The task that ran before it is right below it.**  The newest
  completion is the first one of the stack, and the line above it is the
  task that runs now:

  ```
      ⠋ execute_shell_command (0.0s)
        └ the-command-that-runs
      ✔ execute_shell_command (12ms)
        └ the-command-that-ran-before
  ```

- **The list grows down.**  A task that is done is pushed on the top of
  the stack, and the tasks that were done before it go **down** — one
  line further down for every line the new task takes.  The list never
  grows up.

- **The window is at the current position.**  It is stuck to the **top**
  of the stack, so the newest completion is on the screen, and the window
  scrolls there by itself while a command runs.

- **The price: the tail of a command that is taller than the pane is out
  of reach.**  The pinned task is drawn outside the window, and the keys
  of the pane scroll the stack and not the pinned task.  The whole of the
  command is in the chat history of the session.  "End" is the oldest
  task of the run now: the list is upside down, and its end is the far
  end of the history.

- **The evidence:** `tests/test_tui_current_position.py` and
  `tests/test_tui_task_order.py`, and `investigate/tui-autoscroll/` — the
  report and the probe, which draws the real pane in the real layout at
  the width of the terminal of the operator.  The gate of the repository
  stays green: the known failures stay known, and no new one comes.


#### The command that runs now is on top of the progress pane

- **The operator asked on 2026-11-22** for the command that runs now to
  stand on top of the workflow window:

  > *I also noticed that sometime the currently executed command in not on
  > top of the workflow window but instead it could apear somewhere in the
  > midle of the commands so that completed command (tool) in on top and
  > currently running is in the midle of the list or in the bottom*

- **The list of the tasks was in the order they started.**  The finished
  commands stood above the one that was still going — and in the
  ordinary case, one tool after the other, the command that runs was the
  **last** line of the list.

- **The pane told the operator the wrong command was running.**  The
  framework runs the calls of a turn **concurrently**, and it carries a
  `tool_id` on every `ToolCall` and every `ToolCallResult`.  The TUI
  looked for the record of the call by **name**, so two calls of the same
  tool could not be told apart: the result of the first call closed the
  record of the second one, and the first record spun **for ever**.  The
  pane showed the spinner on a command that was done, and the tick on the
  command that still ran.  The stats handler already used the id — *"the
  workflow runs tool calls concurrently, so the id keeps concurrent calls
  to the same tool apart"* — the TUI did not.

- **The result closes its own record.**  `ToolExecutionRecord` carries the
  `tool_id` of the call, and the record that is closed is the one of that
  id.  The name is the fallback, for the events that carry no id.

- **The command that runs now is on top of the window.**  It is
  **pinned** — drawn above the window of the pane, outside it — so it is
  on top of the window, and it stays there while the operator scrolls
  the history.  The reason is sound: *the running command would scroll
  out of the pane as soon as the log is longer than the pane*.

  The price is the tail of a command that is taller than the pane: it is
  out of the reach of the keys of the pane, and the whole of the command
  is in the chat history of the session.  (See the entry above: *The
  Recent Tool Tasks list grows down*.)

- **The tasks that are done are a log that grows down.**  The oldest
  completion first, the newest at the bottom: a task that is done is
  appended at the bottom of the list, and the tasks that were done before
  it do not move.  The decision of 2026-11-21 — "down" walks *forward* in
  time — stands (§16.1 of `docs/tui/hotkeys.md`).

- **Nothing spins for ever.**  When the run is over, the tasks that still
  run are closed: a task that spins on top of the pane for ever is a lie
  the operator reads.

- **The evidence:** `tests/test_tui_task_order.py` — 11 tests — and
  `investigate/tui-running-task-order/`, the report and the probe, which
  feeds the real state the events the framework really publishes.  Nine
  of the tests fail against the old pane.  The gate of the repository
  stays green: 40 known failures, 0 new, 0 fixed.

#### The home of the operator is not on the screen of the progress pane

- **The operator asked on 2026-11-20** for the path of the agent to be
  shown without the home of the operator:

  > *the agent internally uses user home directory which is file but in
  > the "Workflow & Tool Progress" window it must be shown as a "~/" … the
  > path to user home folder can be used internally but should be hidden
  > in TUI view*

- **The line under the name of the tool carried the home in full.**  The
  pane shows the tool that runs and what it works on, and the path was
  shown as the tool was given it — `/home/<user>/notes/todo.md` on the
  screen of the operator, on every path the agent touched below the home.

- **The cut of the line was in the wrong place.**  The line was cut to
  forty characters in the state — before the view ever saw it — and a cut
  that lands inside the home leaves half of it on the screen:
  `python -m pytest --rootdir=/home/<user>/p`.

- **The hiding is in the view, and the state keeps the truth.**  The agent
  works with the path of the machine — a tool cannot open `~/notes/todo.md`
  — so the state carries the real path and the pane hides the home.  The
  cut follows the hiding: the view decides how much of the line fits on
  the screen, and it cuts what is left.

- **The rule is in one place, and it is the same on every machine.**
  `components/tui/path_display.py` — the home is a whole path component
  (a folder that only starts like it is another folder, and it is left
  alone), the separator behind it stays (the path keeps the spelling of
  its own system — `~/notes` on Linux, `~\Documents` on Windows), and a
  Windows home is hidden the same way: the spelling of the home travels
  with the home, so the check does not need a Windows machine to run.

- **The evidence:** `tests/test_tui_home_path.py` — 23 tests — and
  `investigate/tui-home-path-in-progress/probe_home_path.py`, which renders
  the real panel with the real state.  Three of the tests and six of the
  checks of the probe fail against the old pane.  The gate of the
  repository stays green: 40 known failures, 0 new, 0 fixed.

#### The cursor of the command bar does not hang while an arrow key is held

- **The operator reported on 2026-11-20** that the cursor of the command bar
  stands still while an arrow key is held, and that it jumps to the place it
  belongs to when the key is released:

  > *by holding arrow key to move forward and back the cursor hangs until I
  > release the key, and then it moves to the correct position*

- **The reader waited fifty milliseconds for every control sequence** — even
  for the ones it already had in its buffer.  Twenty arrow keys took **1.005
  seconds** to be read; a key that repeats arrives faster than that, and the
  backlog grew the whole time the key was held.

- **The app asked for one key after the other until the terminal went quiet.**
  A terminal that repeats a key that is held never goes quiet, so the drain of
  the keyboard lasted as long as the key was held — **0.946 seconds** in the
  measurement — and the screen is drawn *after* the drain.  The cursor stood
  still because the screen was never drawn.

- **The reader reads the keys that are waiting, in one piece, and the app
  draws the screen between them.**  The terminal is read once and the keys in
  the buffer are parsed out of it; the keys that arrive while they are parsed
  are read by the next tick.  Twenty arrow keys are now read in **0.000
  seconds**, and the longest drain of the keyboard is **0.000 seconds**.

- **The keys still arrive whole.**  A paste is one key, a lone escape is an
  escape, and a sequence the terminal writes in two pieces is one key — the
  reader waits for the rest of a sequence it is in the middle of reading, as
  it always did.

- **The evidence:** `tests/test_tui_input_reader.py` — 5 new tests, in a
  file that held 6 more — and
  `investigate/tui-arrow-key-repeat/probe_arrow_key_repeat.py`, which drives
  the real reader from a pseudo-terminal.  Two of the tests and two of the
  checks of the probe fail against the old reader, with the numbers above.

#### The iteration of the workflow is on the screen

- **The operator reported on 2026-11-19** that the number in the
  progress pane never moved:

  > *please investigate "Workflow Iteration:" in the "Workflow & Tool
  > Progress" panel, it always remains 0*

- **The number had no publisher.**  The state of the TUI carried the
  iteration, and the only way to write it was
  `TuiState.update_workflow_iteration()` — which was called by
  `TuiEventAdapter.on_workflow_iteration()`, which **nothing called**.
  The hook was waiting for an event that does not exist: the TUI
  adapter registers three callbacks with the consumer (`ToolCall`,
  `ToolCallResult`, `AgentStream`), and the vocabulary of the consumer
  carries no iteration event at all.  The row of the pane was a number
  that nobody wrote, rendered on every frame.

- **The agent counts the iterations, and tells whoever is watching.**
  One iteration is one request to the model.  `take_step()` counts it
  and hands it to an observer (`agent.iteration_observer`) *before* the
  request goes out — so the operator sees the agent working while the
  model is still thinking, and not only when it answers.  The counter
  lives in the store of the workflow, and the store belongs to one
  run: the number starts at one with every run, and nobody has to
  reset it.  The budget that goes with it is the one the workflow was
  started with, so the pane and the agent cannot disagree about how
  much of the run is left.

- **The budget on the screen is the budget of the run.**  The state
  carried ten — a number nothing had measured.  The agent of the
  multi-window console runs with five hundred (`llm.max_iterations`),
  and the pane shows that now.  A budget that nobody gave is not shown
  as one: the row shows the number of the iteration alone, and no bar
  that would be full because of a budget of one.

- **A new request starts the count again.**  A new request is a new
  run: the iteration of the run that just ended does not stay on the
  screen as the iteration of the run that is starting.

- **The hook that nothing called is gone.**  The number comes from the
  agent, where the iteration happens.  A hook that waits for an event
  that does not exist is what made the defect invisible.

- **The test pins the number.**
  `tests/test_tui_iteration_readout.py` drives the real agent against
  a scripted model and checks that the number counts the requests to
  the model, that it starts again with every run, that the budget is
  the one of the run, and that the pane shows both.  Eleven of its
  sixteen tests fail without the fix.

- **The investigation is in `investigate/workflow-iteration-counter/`.**
  The probe renders the pane, reads the source of the repository and
  runs the real agent against a scripted model.  It shows the number —
  `0/10` on the pane while the run had made three requests to the
  model and the budget was five hundred — and it shows that nothing
  published it.

- **What is not in this change.**  The bar of the row is twelve cells
  wide and the budget is five hundred: one cell is forty-two
  iterations, and the bar stays empty through a normal run.  The number
  carries the information; the bar is decoration at that budget, and
  making it useful is a change of the design of the pane.  And a turn
  in which the model asks a question does not spend the budget of the
  run — the agent answers that turn itself, without the check of the
  budget.  That is a separate defect: it changes when a run stops, it
  is reported in the investigation, and it is not fixed here.

#### The icons of the panes of the console are back

- **The operator reported on 2026-11-18** that the border of the
  telemetry panel was rendered incorrectly in the right top corner, and
  on **2026-11-19** decided that the panes keep their icon anyway:

  > *can you return icons for "ℹ️ Agent Telemetry & State" and "⚡
  > Workflow & Tool Progress"*

- **The titles carry an icon**, with the gap between the icon and the
  name of the pane that the operator asked for on 2026-11-19: `⚡
  Agent Telemetry & State` and `⚡ Workflow & Tool Progress`.  (The gap
  is one blank cell — see "The icon of a pane and the name of the pane
  are apart" below.)  The telemetry pane carried the information sign
  when this was written; the operator asked for the icon of the
  progress pane instead — see "The telemetry pane carries the icon of
  the progress pane" above.

- **What the icon costs, measured.**  The width of the icon has to be
  the same for Rich and for the terminal, or the frame of the panel
  breaks.  Rich counts the information sign with the variation
  selector U+FE0F two cells wide — the selector asks for the emoji
  presentation and Rich gives it — while a terminal without an emoji
  font draws the sign one cell wide.  The sign is written **without**
  the selector: it is one cell wide for Rich and for every terminal,
  and the corner of the top border sits on the edge of the panel in
  every one of them.  The glyph the operator sees does not change — a
  terminal that draws the sign one cell wide draws the same glyph with
  and without the selector.  The high voltage sign of the progress
  pane is a wide character and needs no such care: it is two cells
  wide for Rich and for every terminal.

- **A narrow terminal cuts the title at the right, and never at the
  icon.**  The sidebar is 35% of the terminal: the title of the
  telemetry panel is whole from eighty-six columns on, and the title
  of the progress panel — one cell longer — from eighty-nine columns
  on.  Below that the title is cut at the right, and the icon, which is
  the first thing in the title, is never the part that is cut.

- **The width of the title is pinned by a test.**
  `tests/test_tui_panel_border.py` renders the panels at every width
  and asserts that every row of a panel is as wide as the panel, that
  the corner of the top border sits on the right edge of the panel,
  that the title is as wide for Rich as for the terminal, that the
  icon is never the part of the title that is cut, and that the title
  of each pane is whole from the width of the terminal on.  The rows
  of a panel are the same width on a terminal that knows no emoji
  presentation as well — that is the difference the corner of the
  panel depends on.

#### The icon of a pane and the name of the pane are apart

- **The operator asked on 2026-11-19** for a space between the icon of
  the pane and the name of the pane:

  > *add space in "ℹ️ Agent Telemetry & State" between icon and
  > "Agent"*

- **What the source said.**  The title carried one blank cell between
  the icon and the name — U+2139, U+FE0F, U+0020, `Agent Telemetry &
  State` — and the rendered row carried it as well: the bytes the
  console writes are `21 39 fe 0f 20 41 67 65 6e 74` — the information
  sign, the variation selector, one blank cell, then the name of the
  pane.  The blank cell was in the text the console writes; it was not
  *read* as a gap.

- **Why one blank cell is not read as one.**  The icon was drawn as a
  glyph that fills the two cells it takes in the emoji presentation, and
  a letter that follows a filled cell is read as part of the glyph.  A
  terminal that does not know the emoji presentation draws the glyph
  one cell wide and leaves the second cell of the icon empty — the
  blank cell of the gap falls into it.  The gap is one cell in the
  emoji presentation and two cells in the text presentation, and
  neither is a gap that is read as a gap.

- **The icon is as wide in every terminal as Rich measures it**, and
  that is what makes the gap a gap.  The information sign the pane
  carried before is written without the variation selector U+FE0F, so
  Rich measures it the way the terminal draws it — one cell — and the
  blank cell that follows it is a blank cell of the screen: the icon
  sits in its own cell, the name of the pane starts in the next one,
  and the two are apart.  The high voltage sign the panes carry now is
  a wide character: it fills the two cells it takes, for Rich and for
  every terminal, and the blank cell that follows it is a blank cell
  of the screen — the icon sits in its own cells, the name of the pane
  starts in the cell after the gap, and the two are apart.

- **The gap is one blank cell**, in the title of both panes of the
  sidebar: `⚡ Agent Telemetry & State` and `⚡ Workflow & Tool
  Progress`.  The icon of a pane is a wide character: it fills the two
  cells it takes, and the blank cell after it is the gap.  The gap of
  the progress pane is the gap of the telemetry pane — the two panes
  are drawn one above the other in the same sidebar, and a gap in one
  of them and not in the other is read as a difference that is not
  there.

  The gap was two blank cells wide while the icon of the telemetry
  pane carried the variation selector: the terminal drew that icon one
  cell narrower than Rich measured it, and the blank cell of the gap
  fell into the cell the icon did not fill.  Two blank cells were the
  price of a gap that was read at all — and a hole between the icon
  and the name of the pane once the icon fills its cell.  One blank
  cell is the space the operator asked for.

- **What the gap costs, measured.**  The title of the telemetry panel
  is twenty-six cells long and the title of the progress panel
  twenty-seven.  The sidebar is 35% of the terminal: the title of the
  telemetry panel is whole from eighty-six columns on, and the title
  of the progress panel from eighty-nine columns on.  Below that the
  title is cut at the right, and the icon, which is the first thing in
  the title, is never the part that is cut.

- **The gap is pinned by a test.**
  `tests/test_tui_panel_border.py` asserts that the icon of the title
  of both panes is followed by one blank cell before the name of the
  pane, that the blank cell is a blank cell *of the screen* — the
  cells of the row are laid out the way a terminal lays them out, and
  the cell between the icon and the name has to be empty — and that
  the titles are whole from the width of the terminal on.

#### The corner of the panel of the telemetry is drawn once

- **The operator reported it on 2026-11-19:**

  > *still issue with right top corner in Agent Telemetry view "──╮╮"*

  Two corners at the right edge of the panel of the telemetry.

- **The second corner was left over.**  The live screen writes the
  frame of the panel over the frame that was there before it — and the
  frame before the panel of the telemetry is the placeholder of Rich,
  a frame of its own with a corner of its own.  The top border of the
  panel was **one cell shorter** than the frame it replaced: Rich
  counts the icon of the title two cells wide (the variation selector
  U+FE0F asks for the emoji presentation) and the terminal of the
  operator draws the sign one cell wide.  The corner of the new frame
  was drawn one cell inside the edge, the corner of the old frame
  stayed where it was, and the operator read two corners — `──╮╮`.

  | the icon of the title | the columns the corner is drawn in |
  |---|---|
  | the sign with the variation selector | **118 and 119** |
  | the sign without it | **119** — the last column of the terminal |
  | the high voltage sign | **119** — the last column of the terminal |

- **The icon is written without the variation selector now.**  The
  information sign U+2139 is one cell wide for Rich and for every
  terminal, so the top border of the panel is as wide as the rest of
  the frame, and the corner of the panel sits on the edge of the
  panel.  The glyph the operator sees does not change: a terminal that
  draws the sign one cell wide draws the same glyph with and without
  the selector.  The pane carries the high voltage sign now — a wide
  character, two cells wide for Rich and for every terminal — and the
  corner of the panel sits on the edge of the panel in every one of
  them.

  The high voltage sign of the progress pane needs no such care — it
  is a wide character, and it is two cells wide for Rich and for every
  terminal.  That is why the corner of the progress pane was never
  wrong and the corner of the telemetry pane was.

- **The defect is pinned by a test.**  `tests/test_tui_panel_border.py`
  asserts that the title is as wide for Rich as for the terminal, that
  the rows of a panel are the same width on a terminal that knows no
  emoji presentation, and that the corner of the panel is drawn
  **once**, in the last column of the terminal.  The last one is the
  test of the report of the operator: it writes the placeholder of
  Rich and then the panel over it, the way the live screen does, and
  reads the cells of the screen.

  ```
  $ .venv/bin/python -m pytest tests/test_tui_panel_border.py -q
  223 passed
  ```

- **The evidence was measured with a probe, and the probe is not
  kept.**  The probe drew the console into a pty, laid the bytes out
  in a cell grid the way a terminal does, and reported the columns the
  corner of the top border is drawn in — with the icon of the panel
  and with the icon of the previous version.  The numbers it measured
  are the table above.  The operator asked that the investigation not
  be kept, so the folder of the investigation is not in the
  repository.

#### The telemetry panel named four toolkits that were written into the source

- **The operator reported it on 2026-11-18.**  *"Also please check the
  'Toolkits' in telemetry view looks like it does not represent real
  selected tools."*  The row was right about the fact that the agent has
  tools, and wrong about which ones: it said **Git, OS, DB, Math** on
  every machine, in every mode, whatever the operator had selected.

- **The row was a decoration.**  The list was a literal in
  `components/tui/telemetry_view.py`, and the orchestrator wrote the same
  list into the state of the TUI
  (`tui_state.active_toolkits = ["Git", "OS", "DB", "Math"]`).  Nothing
  ever measured anything.  The agent had **156 tools** on this machine
  — among them the tools of GitHub, APT, Linux, Shodan, MikroTik, Excel,
  the data analysis toolkit and the project manager — and the panel named
  four toolkits, none of which was necessarily among the selected ones.

- **The row is a measurement now, and it names the groups.**  The
  orchestrator hands the panel the names of the tools the agent really
  has, and the panel shows what it is told:

  ```
  Tools              8 selected
                    Network
  ```

  and when the operator picked more than one category:

  ```
  Tools              18 selected
                    Operating System, System
                    +1 more
  ```

  The count says how the agent got the tools, so that the number is
  never read as something it is not.  The three modes are three
  different answers, and each of them is the truth about that mode:

  | mode | the agent has | the panel names |
  | --- | --- | --- |
  | the retriever | every tool of every toolkit | `156 indexed` |
  | `--full` | every tool of every toolkit | `134 loaded` |
  | `--select Network` | the eight MikroTik tools | `8 selected` and the group `Network` |

  The groups are named when the operator picked the tools by hand.  In
  the other modes the operator picked no tool at all, and a handful of
  names out of a hundred and fifty would say nothing that the count does
  not say better.

- **The operator looked at the row and said what was missing.**  On
  2026-11-18, with the first version of the row in front of him:
  *"In the telemetry window I would like to see just common name for
  selected group, like Operating System, System, Security and so on."*
  He was right, and the row was wrong in a way nobody had seen yet: the
  picker of `--select` asks for **categories**, and the row named the
  **tools**.  The operator typed `3,12` — *Operating System* and
  *System*, eighteen tools — and the row answered `pwd, ls, +16 more`.
  The name of one tool out of the eleven of a category says nothing
  about the other ten, and the operator did not pick a tool: he picked a
  category.

  The row names the categories now.  `_selected_tool_groups()` in
  `agent-torvalds-mw.py` groups the selected tools the way the picker
  grouped them — by the category in their description — and the panel
  shows the groups.  The tools are still counted: the number on the row
  is the number of tools the agent has, and the names below it are the
  categories they came from.

- **One place decides what the agent has.**  `_agent_tool_inventory()`
  in `agent-torvalds-mw.py` answers the question for the three modes,
  and the very same list is handed to the agent — the retriever indexes
  it, the other modes are given it.  The panel and the agent cannot
  disagree about what the agent can do.

- **The names that do not fit are counted, not cut.**  The panel shows
  two of them and says how many are left.  A list that is cut in the
  middle without saying so is a lie.

- **A row that knows nothing says so.**  When nothing is measured, the
  row shows a dash, like the row of the size of the prompt.  A panel
  that says something the agent does not do is worse than a panel that
  says nothing: the operator reads it and believes it.

- **The evidence.**  `investigate/telemetry-tools/` holds the verifier
  (the panel, in the three modes) and the harness of the change
  (`tests/test_tui_selected_tools_row.py`).

#### The agent answered nothing at all, and the run ended on a turn that said nothing

- **The operator reported it on 2026-11-13.**  Three requests went in.
  The first one worked for three minutes — twenty-three model calls,
  thirty-six tool calls, a project scaffolded on disk — and the agent
  answered **nothing**.  The second request answered **nothing** as
  well.  The third one answered with a promise: *"Let me complete the
  implementation first, then update the README to document it
  accurately."* — and did nothing either.

- **The answer was dropped twice on the way to the screen.**  The console
  path built the answer with `str(result)`, and `AgentOutput.__str__`
  returns the **text** of the answer and nothing else — the `thinking`
  block of the model was dropped there.  An answer that carried nothing
  but a thinking therefore became an empty string, and
  `console.print(Markdown(""))` prints **nothing at all**: not an error,
  not a warning, not a note.

- **The answer the operator reads is rendered now.**
  `to_answer_string()` in `components/chat_message.py` returns the text
  of the model, and when there is none it says so and shows the thinking
  of the model under it — the operator sees what the model was about to
  do instead of nothing at all.  The function **never returns an empty
  string**: an answer that cannot be rendered is still an answer, and
  the operator is told that the model ended the turn without one.

  ```python
  from components.chat_message import NO_ANSWER, to_answer_string

  answer = to_answer_string(result)
  ```

- **A turn that says nothing does not end the run.**  The agent ended the
  workflow on the first turn without a tool call, whatever the model said
  in it — including a sentence that promises work instead of doing it.
  A turn with neither text nor a tool call now gets **one more turn**:
  the empty turn of the model stays in the scratchpad, a note that says
  what went wrong follows it, and the model can see what it did.  A model
  that says nothing a second time ends the run — and the answer says
  plainly that the model ended the turn without an answer.  One turn, not
  two: every empty turn costs a full round-trip.

- **The window the agent sent was fiction.**  When neither `/api/ps` nor
  the Modelfile answered, the agent asked the server for the
  **advertised maximum** of the model — a million tokens.  The server
  clamps the request to what the hardware allows, and the model stops
  fitting on the GPU: 3.09 GB of VRAM instead of 6.64 GB, measured.  The
  advertised maximum is the **capacity** of the model, not the window of
  the server, and it is not sent any more — the configured window is used
  when there is one, and the log says that the window is unknown when
  there is none.  The window that is sent is sized to the prompt that is
  about to go out, with room above it for the answer, and it is **never
  lowered**: a window that changes in both directions makes the server
  give the cache back and take it again with every request.

- **The tests are in `tests/test_silent_turn.py` and
  `tests/test_ollama_context_window.py`.**  They pin the silent turn,
  the answer that is never empty, the console that prints a line instead
  of an empty box, and the window that is not the advertised maximum.
  The gate of the repository stays green: 40 known failures, 0 new,
  0 fixed.

  ```bash
  .venv/bin/pytest tests/test_silent_turn.py tests/test_ollama_context_window.py -v
  ```

- **The whole story is in `investigate/agent-empty-answer/`.**  The
  investigation is in `INVESTIGATION_REPORT.md`, the change is in
  `IMPLEMENTATION_REPORT.md`, and the probes that measured the silence
  are next to them.

#### The memory buffer of the agent trimmed the history in quadratic time

- **The finding came out of the work on the session picker (2026-11-13).**
  The picker was slow because the **count of the messages in the header**
  was slow, and the count was slow because of the memory buffer of
  LlamaIndex:

  ```python
  # llama_index/core/memory/chat_memory_buffer.py
  while token_count > self.token_limit and message_count > 1:
      message_count -= 1
      ...
      cur_messages = chat_history[-message_count:]
      token_count = self._token_count_for_messages(cur_messages)   # again
  ```

  Every step of the loop counts the tokens of the **whole window
  again**.  The work is quadratic, and the agent pays it on **every
  turn**: the buffer is asked for its messages every time a request is
  built.  The history of the heaviest session of the operator is 15 MB
  — 6204 messages — and the trimming of it takes **forty seconds**.

- **The buffer of the project trims in one pass.**
  `chat_manager.memory.TrimmingChatMemoryBuffer` is the buffer of
  LlamaIndex with a `get()` that walks the tail of the history **once**
  and stops at the limit: the messages are counted one by one, from the
  end, and only the tail is ever counted.

  | | the buffer of LlamaIndex | the buffer of the project |
  |---|---|---|
  | 6204 messages (15 MB) | **39.467 s** | **0.009 s** |

- **The answer is the answer of the library.**  The same messages, in
  the same order — including the rule that a window may not open with
  an assistant or a tool message, and the rule that a message longer
  than the limit is kept on its own.  The tests compare the two, message
  by message, for a dozen histories, for the roles, and for a hundred
  random ones.

  ```python
  # chat_manager/tests/test_memory.py
  .venv/bin/python -m pytest chat_manager/tests/test_memory.py -v
  ```

- **What is left of a turn** is the reading of the whole history from
  the database — 15 MB for the heaviest session.  That is the design of
  the message store of LlamaIndex: the history of a session is one row,
  and the buffer asks for it on every turn.

#### The choice of the chat session froze the TUI, and the digit arrived too late

- **The operator reported it on 2026-11-13:**

  > *ok here is issue with chat session selection, by typing numeber and press
  > enter the agent hangs about a aouple of second and the digit after session
  > is loaded*

  > *we have an issue with chat session selection, first of all it takes a couple
  > of seonds to load session, the agent hangs for this time can we run it in
  > background as background job*

- **The answer was applied in the loop that paints the layout.**  The
  terminal is in cbreak mode — the echo of the terminal is off and the
  TUI draws what the operator types.  A character that is typed is put
  into the buffer of the state and painted by the **next frame**.  The
  work of the answer was done in that same loop, so there was no next
  frame until the work was done: the digit the operator typed showed up
  together with the confirmation, and it looked as if the answer had
  come *after* the session was loaded.

- **The answer is taken at once, and the work is a job.**  The answer
  leaves the command bar the moment the operator presses Enter, and the
  pane says what is being done:

  ```
  ╭─ 📄 Markdown Document Viewer ─────────────────────────────╮
  │                    💬 Select a Chat Session                │
  │                                                             │
  │  **Answer:** `2`                                            │
  │                                                             │
  │  ⏳ Loading the session…                                    │
  ╰─────────────────────────────────────────────────────────────╯
  ```

  The database and the tokenizer are touched in a **thread**
  (`asyncio.to_thread`), so the event loop keeps painting while they
  work.  The rules of the answer are not touched: the number, the
  `new <name>` and the empty answer mean what they meant before — see
  `chat_manager/session_selector.py`, which both front-ends share.

- **The seconds came from the count of the messages in the header.**
  The switch of the session takes **16 ms**; the count took **40
  seconds**.  The memory buffer of LlamaIndex answers that question
  with a loop that counts the tokens of the **whole window again on
  every step** — the work is quadratic, and the history of the heaviest
  session is 15 MB:

  ```python
  # llama_index/core/memory/chat_memory_buffer.py
  while token_count > self.token_limit and message_count > 1:
      message_count -= 1
      cur_messages = chat_history[-message_count:]
      token_count = self._token_count_for_messages(cur_messages)   # again
  ```

  `chat_manager.stats.count_messages_within_limit()` answers the same
  question by walking the history **once**, from the end, and stopping
  at the limit.  The answer is the answer of the buffer — the tests
  compare the two, message by message, for a dozen histories.

  | | the buffer of LlamaIndex | the count of the project |
  |---|---|---|
  | 6204 messages (15 MB) | **40.379 s** | **0.568 s** |

- **The measurements, with the probe of the investigation:**

  | | before | after |
  |---|---|---|
  | the Enter key cost the loop | 40 364 ms | **0.0 ms** |
  | the digit is on the screen at once | no | **yes** |
  | the pane named the session after | 40.36 s | **0.06 s** |
  | the count of the header arrived after | 40.26 s | **1.59 s** |
  | the frames painted while it was loaded | 0 | **65** |

  `investigate/tui-session-selection/probe_session_selection_background.py`
  drives the production `TuiApp` against the database of the operator,
  picks the session with the longest history, and restores the session
  that was active before it ran.

- **What the agent sends to the model is not changed.**  The memory
  buffer is the one of LlamaIndex, and the trimming of the history is
  the one of the library.  The fast count feeds the **number in the
  header** — a number for the operator, not a decision.

- **The new tests are in the suite:**
  `tests/test_tui_session_selection.py` (the answer is on the screen at
  once, the loop is not blocked while the job works, a second answer is
  ignored, the chat commands run in the background),
  `chat_manager/tests/test_stats.py` (the count is the answer of the
  memory buffer) and `chat_manager/tests/test_manager.py` (the manager
  counts the messages of the buffer).

#### The TUI loaded the last chat session and never asked which one

- **The operator reported it on 2026-11-13:**

  > *by running TUI agent I cannot chose chat from DB the agent does not
  > propose select one it just loads the last one*

- **The TUI skipped the menu, and nobody missed it.**  The multi-window
  orchestrator asked the operator which session to work in with one
  condition:

  ```python
  # agent-torvalds-mw.py
  if not args.no_session_select and not use_tui:
  ```

  `not use_tui` switched the whole block off.  The agent restored the
  session that was active at the end of the last run and started
  working in it — with **27 sessions** in the database and no way to
  pick one.  The classic orchestrator has no such condition, and it
  asks.

- **The TUI asks now — inside its own layout.**  The picker of the
  sessions is in the document pane, and **the agent waits for the
  answer**:

  ```
  ╭─ 📄 Markdown Document Viewer ─────────────────────────────╮
  │                    💬 Select a Chat Session                │
  │                                                             │
  │  Sessions: 27  •  the active one is marked ★               │
  │                                                             │
  │  How to select:                                             │
  │                                                             │
  │   • Type the number of the session and press Enter.         │
  │   • Press Enter alone to keep the session that is active now.│
  │   • \chat-select <session_id> also works — the id is in     │
  │     \chat-sessions.                                         │
  │                                                             │
  │    #  Session                      Type     Created         │
  │    1  objective-control-001        custom   2026-11-09 10:40 │
  │    2  agent-torvald-ollama-intern…  custom   2026-11-09 08:03 │
  │    4  ★ agent-torvald-project-002  custom   2026-11-08 12:15 │
  │    ...                                                        │
  ╰─────────────────────────────────────────────────────────────╯
  ```

  A question typed before the choice would run in the session that was
  active last — the defect the picker came to close.  So the agent is
  held idle until the operator has answered.

  The classic console asks the same question **in the terminal**,
  before the REPL starts, exactly as it always did.  The two
  front-ends share the rules and the numbering:
  `chat_manager.session_selector.apply_session_answer`.

- **Inside the TUI, a session was chosen by a 36-character id.**
  `\chat-select` took a session id, and the id had to be read off
  `\chat-sessions` — a table whose rows are wider than the document
  pane, so the id was folded in the middle and had to be copied by
  hand.

  | | before | after |
  |---|---|---|
  | choose a session in the TUI | `\chat-select <36-char-uuid>` | `\chat-select 4` |
  | see the sessions | the table with the ids | `\chat-select` — a numbered picker |
  | the numbering | — | the number of the session in the list — the same number in the startup menu, in `\chat-sessions` and in the picker |

  The picker leaves the id out on purpose.  A row of `\chat-sessions` is
  121 characters long in a document pane that is 74 characters wide,
  and the id in the middle of it is exactly what has to be copied by
  hand.  A *name* may still wrap — that is a name, and it stays
  readable.

- **The measurements, with the probe of the investigation:**

  | | before | after |
  |---|---|---|
  | the TUI asks the operator | **no** | **yes** |
  | the answer switches the session | — | **yes** |
  | the classic console asks the operator | yes | yes |
  | the answer switches the session | yes | yes |

  `investigate/tui-session-selection/probe_session_selection.py` runs
  the real `agent-torvalds-mw.py` and the real `agent-torvalds.py` on
  a pty of their own, waits for the question to appear on the screen,
  answers it with the number of a session, and looks for the outcome in
  the byte stream the operator receives.

- **The new tests are in the suite: `tests/test_tui_session_selection.py`**
  (32).  Among them the one that matters most: the buffer of the agent
  is rebuilt for the session that was picked, and it is bound to the
  `chat_key` of that session.

  ```bash
  .venv/bin/python scripts/ci_test_gate.py

  known failures in the baseline : 40
  failures in this run            : 40
  new failures                    : 0
  fixed since the baseline        : 0
  ```

  The 40 are the known state of the repository, not a regression.

#### The selection picked up the wrong pane, and the screen blinked

- **The operator reported it on 2026-11-13:**

  > *Please check the copied text from as you can see it is not posible to
  > select test from main window only, it also selects content from
  > "Workflow & Tools Progress" window.*

  and, separately:

  > *I have notised that the an entire screen is blinking diring processing
  > request*

- **Rich believes the terminal is a different size than it is.**  Rich
  reads `COLUMNS` and `LINES` from the environment *before* it asks the
  terminal, and the shell exports them as a snapshot of the size the
  terminal had when the shell started:

  ```python
  # rich/console.py - Console.size
          columns = self._environ.get("COLUMNS")
          if columns is not None and columns.isdigit():
              width = int(columns)          # ← the environment wins
          lines = self._environ.get("LINES")
          if lines is not None and lines.isdigit():
              height = int(lines)            # ← the environment wins
  ```

  The TUI therefore laid itself out for a terminal that is not there.
  The frame was wider than the screen, the terminal folded it, the panes
  left their columns — and the screen scrolled 26 rows on every one of
  the 15 frames a second.  A selection is made by *column*, so the
  border of the progress pane was standing in the answer of the agent,
  and the operator copied both.

- **The console of the TUI asks the terminal now.**
  `components/tui/terminal_size.py` builds the console with an
  environment that carries no `COLUMNS` and no `LINES`, so
  `Console.size` falls through to `os.get_terminal_size()` — the size
  that is true *now*, and that follows a resize.

- **The log of the agent landed on the alternate screen.**  The handler
  of the root logger writes to `stderr`, and the agent logs on every
  iteration of its loop (`components/hitl_agent.py`, `logger.info("Context:
  %s", ...)`).  With `Live(screen=True, redirect_stderr=False)` that
  line was written straight onto the layout and scrolled it — the part
  of the blink that showed exactly while a request ran.

  The operator decided: *"the log must go into file, not painted
  over"*.  `components/tui/log_routing.py` takes the terminal handlers
  of the root logger away for the time of the TUI, and a file handler
  takes their place: the file the operator configured
  (`--log-file`), or the default of the project
  (`~/.torvalds/logs/agent.log`).  It rotates, and it is private
  (`0600`) — the log carries the prompts, the tool output and the
  answers of the model.

  | terminal 120×40, 2.5 s of the TUI | before | after |
  |---|---|---|
  | the size Rich believes | 229×33 | **120×40** |
  | the frame overflows the terminal | yes | **no** |
  | screen scrolls | **988** | **0** |
  | the pane separator on the screen | column 27 | **column 77** |
  | rows with the panes misplaced | **14** | **0** |
  | the log of the agent on the screen | 6 lines | **0 lines** |
  | the log of the agent in the file | — | **6 lines** |

- **The probe never touches the terminal of the operator.**
  `investigate/tui-selection-and-flicker/probe_selection_and_flicker.py`
  runs the TUI four times in a pty of its own and replays the byte
  stream through a terminal emulator
  (`investigate/tui-selection-and-flicker/repro/term_emulator.py`).
  The investigation is in
  `investigate/tui-selection-and-flicker/investigation_tui_selection_and_flicker.md`.

#### The question of the agent never reached the operator in the TUI

- **Since 2026-10-25, every question in the multi-window TUI raised an
  `AttributeError` before it could wait for an answer.**  The commit
  `dca06b9` ("make a list of choices a menu, and teach the TUI the
  answer type") taught the *adapter* of the TUI the kind of answer the
  pending question wants:

  ```python
  class TuiEventAdapter:
      def __init__(self, state: TuiState):
          self.state = state
          self._input_type = "text"

      def set_input_type(self, input_type: str) -> None:
          ...
  ```

  and changed the **input module** to read that attribute:

  ```python
  class TuiInputModule:
      def __init__(self, state: TuiState):
          self.state = state          # ← no _input_type here

      async def prompt_with_status(self, ...):
          ...
          self.state.hitl_input_type = self._input_type   # ← AttributeError
  ```

  The module never defined it, and the consumer only calls
  `set_input_type()` when the module has one — so the attribute was
  never set, and the question died on the way to the operator.

- **What the operator saw was nothing at all.**  The question is
  rendered into the *silent* console of the TUI, and the footer — the
  only place the operator can see it — is filled by the module that
  crashed.  The exception was caught by `EventConsumer.ask_question`,
  which then answered the agent with the **default answer** and
  reported it as a timeout.  The agent carried on as if nobody had been
  asked anything, which is exactly what "the agent never asks me
  anything" and "what I type is invisible" describe.

- **The fix is the two lines the module was missing.**  The module knows
  the kind of answer now, and it can be told:

  ```python
  class TuiInputModule:
      def __init__(self, state: TuiState):
          self.state = state
          self._input_type = "text"

      def set_input_type(self, input_type: str) -> None:
          """Tell the module what kind of answer the pending question wants."""
          if input_type:
              self._input_type = input_type
  ```

  The footer labels the prompt by the kind of answer again — "Answer:",
  "Yes/No:", "Option:" or "Password:" — and the question reaches the
  operator.

- **The proof is `tests/test_tui_input_module.py`** — six tests, and
  every one of them fails without the fix:

  | | Without the fix | With the fix |
  |---|---|---|
  | `tests/test_tui_input_module.py` | **6 failed** | **6 passed** |
  | the manual test (`scripts/manual_hitl_privilege_test.py`) | the question never arrives | the answer arrives, and the typed text is on the screen |
  | the CI gate | — | no new failure — the same 40 known failures |

  The gate is the run that decides — `.venv/bin/python
  scripts/ci_test_gate.py` — and it counts the failures of the whole
  repository, `tests/` and `toolkits/` alike:

  ```
  known failures in the baseline : 40
  failures in this run            : 40
  new failures                    : 0
  fixed since the baseline        : 0
  ```

  **The 40 are the known failures of the repository** — 39 failures and
  1 error, listed one by one in `tests/ci_baseline.txt`.  They sit in
  nine files, and not one of them is in this path: the change breaks
  nothing.

#### The terminal is given back after a privileged command

- **The operator reported that the terminal goes mute after a command
  that asked for the sudo password in a window**, and pointed at
  [pyinvoke/invoke#303](https://github.com/pyinvoke/invoke/issues/303) —
  the same defect in another project: the process that changed the
  terminal settings died in the middle of the question and never gave
  them back.

  The evidence is in `investigate/privilege-terminal-echo/` — the report,
  the proposal and the probe that measures it.

- **The question in a window does not damage the terminal.**  It was
  measured, in a pty of the probe's own: the echo is still on after a
  command that was escalated through `pkexec` and polkit.

- **The paths that ask on the terminal do.**  The `sudo` fallback (when
  there is no polkit agent to ask), the textual agent of `pkexec` (at a
  console, when no window answers), and the whiptail dialog of the APT
  toolkit all switch the **echo off** to read the password.  The agent
  killed the child when the timeout fired — with **SIGKILL**, which
  cannot be caught — and it killed only the shell, not the `sudo`
  behind it.  The terminal kept the echo-off state, and the operator was
  left typing into a terminal that showed nothing.

- **Four changes, and one rule behind them.**

  | The change | What it does |
  |---|---|
  | the terminal is held around every command | the attributes are read before the command and written back in a `finally` — whatever the command did to it, and whether the timeout killed it |
  | the timeout ends the **whole tree** | a SIGTERM first, so a child that can catch it gives the terminal back itself; a SIGKILL after the grace period, for a child that does not care |
  | the question never lands on the terminal | `--disable-internal-agent` is always passed, and the gate refuses to escalate when no window can be shown |
  | the `sudo` fallback is gone | a command that needs root on a machine without a polkit agent is **refused with the reason**, instead of being run as a `sudo` that asks on a terminal the agent cannot give back |

- **The rule is the one of invoke#303:** whoever changes the state of
  the terminal gives it back — and the give-back runs even when the
  process is interrupted.  The two other places in the project that
  switch the terminal off — the masked password of
  `components/console_input_module.py` and the reader of
  `components/tui/input_reader.py` — already keep it that way.

- **The probe proves it.**
  `investigate/privilege-terminal-echo/probe_privilege_terminal.py`
  runs five measurements against the real code of the repository, in a
  pty of its own, so it never touches the terminal of the operator.

  | | Before | After |
  |---|---|---|
  | the probe | exit **1** — *"the terminal was left mute"* | exit **0** — *"the terminal was given back in every measurement"* |
  | the question on the terminal (`sudo -v`) | the echo is **OFF** | the echo is **on** |
  | the mechanism — a child that only switches the echo off | the echo is **OFF** | the echo is **on** |
  | the child after the timeout | the `sudo` behind the shell is **still alive** | the tree is gone |

- **The tests are in `toolkits/linux-toolkit/tests/`** —
  `test_privilege_timeout.py` (the tree that is ended with the command,
  the child that is given the chance to end by itself, and the refusal
  with the reason), `test_privilege_terminal.py` (the question, the
  input, and the terminal) and `test_privilege.py` (the gate and the
  rewrite).  They are offline and hermetic: no test runs `pkexec`, no
  test opens a window, and every check that needs a terminal runs
  against a pty of its own.

  The new tests were run against the code **before** the change, and
  they fail there — *"the grandchild outlived the timeout of the
  command"* — and they pass after it.

- **What is deliberately not in this change:** the whiptail dialog of
  the APT toolkit has the same defect, and it needs the screen as well
  as the echo — another component, another contract, another change.
  The cbreak mode of the TUI is not a defect: the TUI draws the screen
  itself.  A `kill -9` of the agent cannot be answered by any program,
  and the textual agent of polkit is upstream's code — the toolkit's
  job is to stop it from being used, not to repair it.

#### The terminal of the operator was left mute after a command that needed root

- **The operator reported it on 2026-11-10:**

  > *ok I see the same issue with hidden typing, afetr agnet runs pexdec
  > to ask root password I can notice this issue when the termo=inal does
  > not show typed characters*

  The same hidden typing as the report of 2026-11-09, this time after
  the path of the privileged command.

- **The question of a privilege escalation was asked on the terminal of
  the operator — in one of the two modes.**  `pkexec` falls back to its
  own textual agent when no graphical agent answers, and that agent asks
  the password **on the terminal**, through a helper that reads the
  answer from `/dev/tty` with the **echo off** — the helper changes the
  attributes of the terminal, and `libpolkit-agent-1` carries
  `tcsetattr` and `tcgetattr` for exactly that.  The operator typed a
  password into a terminal that showed nothing of it.

  The flag that stops it, `--disable-internal-agent`, was added **only
  when the terminal belonged to an application that draws the screen** —
  a snapshot of the echo, read when the plan was made.  On an ordinary
  console — the classic REPL, a session over SSH — the echo is on, and
  the flag was left out.

  The flag is now **always** passed.  The gate of the feature already
  refuses to escalate when no window can be shown, so the question is
  asked in the window or not at all.

- **The child of an escalated command inherited the terminal.**  It runs
  as another user, and it could read the keystrokes of the operator —
  the input reader of the TUI competes with it for every one of them —
  and it could ask a question the operator cannot answer.  An escalated
  command gets `stdin=subprocess.DEVNULL` now; an ordinary command keeps
  the terminal, as it always did.

- **The terminal was never given back.**  The state of a terminal
  belongs to the terminal, not to the process: a command that took the
  terminal over and was killed by the timeout of the command
  (`subprocess.run` sends `SIGKILL`) left the echo off, and the operator
  typed into a terminal that showed nothing of it — and that state
  outlived the agent.

  The toolkit snapshots the controlling terminal before it runs a
  command and puts it back afterwards, whatever the command did to it.
  The restore has three guards, because the terminal of the operator is
  not always willing: nothing is written when the terminal was not
  changed, `TCSANOW` is used instead of the `TCSADRAIN` that waits for
  the output of a terminal nobody reads, and the restore runs in a
  thread of its own — a terminal that refuses to give its attributes
  back cannot hold the agent.  The block was measured on the terminal of
  the operator: the same script returned in a thousandth of a second on
  one run, and never returned on the next.

- **The measurements are in `investigate/pkexec-hidden-typing/`.**  The
  probe measures the three things that decide it — the flag, the input
  and the terminal — against a pty of its own:

  | | Before | After |
  |---|---|---|
  | the textual agent may ask | **YES** (on an ordinary console) | no |
  | the standard input of an escalated command | the terminal | nothing |
  | the terminal after the command | **mute** | as it was found |

  The ten new tests are in
  `toolkits/linux-toolkit/tests/test_privilege_terminal.py`.  They are
  offline and hermetic: no test runs `pkexec`, no test opens a window,
  and every check that needs a terminal runs against a pty of its own.

- **What was deliberately not in this change, and what became of it:**
  the timeout of a command and the `sudo` that is left alone when no
  window can be shown were both changes of their own, and both landed
  with the change above — *"The terminal is given back after a
  privileged command"*.  The `TCSADRAIN` of the console input module —
  the other password prompt of the project — carries the same wait, and
  it is a change in another component.

#### The operator could not see what they typed while the agent asked a question

- **The line the operator types on was not on the screen.**  The
  operator reported it on 2026-11-09:

  > *after agent response sometime by typint I do not see what is typed
  > looks like it is hidded even after leaving agent app the typing in
  > terminal is hidden*

  The text was in the application the whole time — it was never drawn.
  The footer of the TUI is a partition of the layout with a fixed
  height of three lines: a border, one line of content, a border.  The
  command bar fits in one line of content.  The HITL panel does not —
  it carries the question of the agent *and* the line the answer is
  typed on — and a panel that is taller than its partition is cropped
  from the bottom.  The answer is the last line of the panel, so the
  answer was the first thing to go.

  ```
  --- the footer of the TUI, with a question waiting ---
     │ 🤖 AGENT QUESTION: Which file should I read?                            │
  ```

  The height the panel needs is measured now, and the partition is
  given that many lines while a question is waiting.  The command bar
  keeps the height it has always had — it is one line of content, and
  the hints beside it are as long as they have been.

  ```
     │ 🤖 AGENT QUESTION: Which file should I read?                                                 │
     │ Answer: rm -rf [a-z] now                                                  [Enter to confirm] │
  ```

- **The typed text was read as markup.**  The HITL panel put the typed
  text into the markup of Rich without escaping it, so Rich read the
  square brackets as tags and swallowed the text between them:

  | Typed | On the screen |
  |---|---|
  | `rm -rf [a-z]` | `Answer: rm -rf` |
  | `a[b]c` | `Answer: ac` |

  The command bar — the same text, one branch up — escaped it
  correctly, and so does the HITL panel now.  A bracket that closed a
  tag Rich never opened also took the panel down with a
  `MarkupError`; it does not any more.

- **The terminal was left mute when the agent did not exit on its
  own.**  The reader of the keyboard puts the terminal into cbreak
  mode, and cbreak switches the echo off — the TUI draws the typed
  text itself.  That state belongs to the **terminal**, not to the
  process, so it outlives the agent: a terminal left in cbreak mode
  shows nothing of what is typed, and it stays that way after the
  agent is gone.

  The ordinary exits give the terminal back, and they always have:
  `\exit`, Ctrl-D, Ctrl-C and `kill` all leave the echo on.  What was
  not covered is an exit that no handler runs — an exception outside
  the loop, an exit that skips the cleanup.  The reader registers its
  own `stop()` with `atexit`, so every exit that runs the atexit
  handlers gives the terminal back.

  A `kill -9` still leaves the terminal mute: SIGKILL cannot be
  caught, and no program can answer for it.  `stty sane` gives the
  terminal back.

- **The evidence is in `investigate/tui-hidden-input/`.**  The probe
  (`probe_hidden_input.py`) renders the TUI the way the app does, and
  it checks the terminal against a pty of its own, so it never touches
  the terminal of the operator.  Before the change: *"the operator sees
  it: NO"*.  After: the typed text is on the screen, and the terminal
  is given back.  The fourteen tests are in
  `tests/test_tui_footer.py`.

#### The frames of the agent were written twice, and at the ERROR level

- **One failed request put two copies of the frames in the log, both at
  the ERROR level.**  `components/event_consumer.py` logged the failure
  with `exc_info=True`, and `components/llm_errors.py` logged the same
  failure with `exc_info=exc`.  The frames say where the failure
  happened *inside the agent* — they are of no use to anybody who did
  not write the agent, and they bury the one line that matters, which is
  what the server said.

  The ERROR record keeps the message — *"The request failed: Internal
  Server Error (ref: …) (status code: 500)"* — and the frames are
  written as a second record, under the DEBUG level:

  ```
  ERROR    components.llm_errors   The request failed: Internal Server Error (ref: bc97453e-…) (status code: 500)
  DEBUG    components.llm_errors   The request failed — the frames of the agent:
  Traceback (most recent call last):
    ...
  ```

  The operator asks for the frames with `--log-level DEBUG`.

- **The wording of the failure would have lost its provider.**  The
  retrying LLM lives in a module of its own, and
  `provider_of_the_llm()` looked at the module of the class of the LLM
  alone — the failure would have been described as *"The model server
  failed"* instead of *"The Ollama server failed"*.  The whole line of
  ancestors of the LLM is looked at now, so a subclass of the LLM of a
  provider is still that provider.

#### The cache broke under a value it could not hold, and under a second agent

- **One value that JSON could not hold broke the cache for the rest of
  the session.**  `save_to_cache` takes any value the tool call hands
  it.  Give it one that JSON cannot carry, and the value stayed in the
  cache in memory — so every later write carried it and failed again:

  ```
  save_to_cache("context.custom", object())
    -> "Error saving to cache: Object of type object is not JSON serializable"

  log_error("boom")  -> TypeError: Object of type object is not JSON serializable
  start_session()    -> TypeError: Object of type object is not JSON serializable
  ```

  `log_error` is called from the `except` handler of the model call in
  `agent-torvalds.py` and `agent-torvalds-mw.py`, so a poisoned cache
  turned an ordinary failure of the model into an unhandled exception
  in the error path of the agent.

  The value is now dropped, and reported.  The cache is serialised as a
  *copy*, the copy is what is written, and the copy — without the value
  — is what the cache holds afterwards.  The caller is told what was
  left out, and the later writes go through.

- **Two agents at once crashed on the same temp file.**  The temp file
  had a fixed name — `agent_cache.tmp` — so every writer, in every
  process, wrote to the same one, and one writer's rename left the
  other with nothing to rename:

  ```
  FileNotFoundError: [Errno 2] No such file or directory:
      '~/.cache/torvalds/agent_cache.tmp' -> '~/.cache/torvalds/agent_cache.json'
  ```

  The temp file now belongs to the writer alone (`tempfile.mkstemp` in
  the folder of the cache), and it is removed when the write fails.  The
  write is serialised by a lock, and an `fsync` before the rename makes
  the rename durable, and not only atomic.

- **A save wiped what another agent had written.**  The whole file was
  rewritten from the writer's own copy in memory, so the second of two
  agents erased the entries of the first one — the errors, the
  sessions, the git repos, the request statistics.

  The file is now read again under the lock, and only what *this*
  writer changed since it loaded the cache is applied to it.  The
  sections that grow — the error log, the sessions, the request
  statistics, the frequent commands — are merged by identity, so the
  entries of both agents survive, and an entry that was written again
  replaces its earlier version instead of being added a second time.

- **A damaged cache file was silent.**  A file that could not be read
  was replaced with an empty cache, and nothing said so.  The file that
  cannot be read is now reported — in the log, and in the status of the
  cache — and it is left as it is.

#### A failure of the model server was shown as a stack trace

- **The chat showed a traceback when the model server failed.**  The
  agent answered a failed request with the exception and the whole
  stack trace:

  ```
  Error: Internal Server Error (ref: 5da53c14-e0ba-41ea-9ae5-3fec8c43ef64) (status code: 500) (status code: 500)
  Traceback (most recent call last):
    File ".../site-packages/ollama/_client.py", line 809, in inner
      raise ResponseError(e.response.text, e.response.status_code) from None
    ...
  ```

  The traceback shows where the failure happened *inside the agent*,
  and it hides the one thing that matters: the **server** failed.  The
  operator was given forty frames of the agent and no hint of what to
  do about it.

  The chat now says what actually went wrong:

  > The Ollama server failed (HTTP 500). The request went to
  > http://localhost:11434. The usual causes are a model that crashed
  > and a model that ran out of memory - `ollama ps` shows whether a
  > model is loaded, and the server log says why it died. Reference:
  > 5da53c14-e0ba-41ea-9ae5-3fec8c43ef64.

  The traceback is not lost - it goes to the log, where it belongs.

  The other failures of the model server are named as well: the model
  that is not pulled (404), the request the server rejected (400), the
  server that cannot be reached at all, and the request that timed out.
  An error nobody knows is still shown as it is - just without the
  frames.

- **The wording named Ollama whatever failed.**  The message was the
  words of one backend, so a failure of another one was described in
  words that were wrong for it: a rejected key would have been
  answered with "the model was not found - pull it with `ollama pull`".

  The wording now follows the backend the failure came from - Ollama,
  the Anthropic API or the OpenAI API - and the backend is found twice:
  from the failure itself, which is the better witness, and from the
  LLM the agent holds, which is the fallback for the failures that say
  nothing.  Ollama turns a refused connection into a plain
  `ConnectionError`, and that failure names nobody.

  Each backend is told what to do about the failure it gave:

  > The Anthropic API refused the request (HTTP 401). The request went
  > to https://api.anthropic.com. Anthropic wants an API key: set
  > `ANTHROPIC_API_KEY`, and check that it belongs to the account that
  > may use the model. Reference: req_abc123.

  A failure that names no backend at all is described in the words of
  any backend, and no backend is named.

  The module depends on no provider package - not even on the one that
  raised the error - so it reads a failure the way every HTTP client
  reports it: a status code, a text and a class name.

- **`components/ollama_config.py` learned to name the endpoint of
  whatever serves the model.**  `get_configured_base_url(default)`
  resolves the endpoint of any backend, and `get_ollama_base_url()` is
  kept, as the name the rest of the agent already uses.

- **The wording reached two entry points of four.**  The agent is run
  in four ways, and each of them answers a failed request: the classic
  console, the panel of the multi-window console, the chat of the
  multi-window console and the llama.cpp console.  The wording was put
  in the first two, and the other two kept the traceback:

  ```
  Error: Internal Server Error (ref: 5da53c14-...)
  Traceback (most recent call last):
    File ".../agent-torvalds-mw.py", line 1055, in prompt_handler
      import traceback
    ...
  ```

  The chat of the multi-window console is the one the operator meets
  most often, and it is the one that kept pasting the frames of the
  agent into the chat.  It says now what the other two say, and the
  llama.cpp console says it too.

  A wording that reaches some of the entry points and not the others is
  a wording that is there by accident, so the tests hold every entry
  point to it: the chat of each of them carries the message, and not
  the frames.  The tests were broken once on purpose, and they failed.

#### The rule about stray test files named a folder that no longer exists

- **The skip list of the rule about stray test files carried the name of
  the retired clone folder.**  The folder is gone, and the rule was a
  name in a list — a list that had to be remembered, and a name that
  pointed at nothing.

  The rule is now a fact about the tree rather than a remembered name:
  a directory that carries its own `.git` is a copy of the repository,
  and a copy of the repository is not part of this repository.  It holds
  a whole copy of the suite, and a rule about the files of this
  repository must not read the files of the copy.  The rule holds
  whatever the copy is called.

  The rule was proved in one direction only — it must ignore a copy —
  and a rule that only ignores things can also ignore too much.  It now
  proves the other side as well: a directory that carries no `.git` is
  not a copy, so it is walked, and a test file in it is a stray like
  any other.  With the rule broken either way, the proof fails.

#### The deployment harness named a folder that no longer exists

- **The skip list of the deployment harness carried the name of the
  retired clone folder.**  The folder is gone, and the rule was a name
  in a list — a list that had to be remembered, and a name that pointed
  at nothing.

  The rule is now a fact about the tree rather than a remembered name:
  a directory that carries its own `.git` is a copy of the repository,
  and a copy of the repository is not part of the contract.  It holds
  its own copy of the script and its own copy of the harness, and
  neither is a breach.  The rule holds whatever the copy is called.

  The proof grew the matching case: the contract must **not** report
  the script that lives inside a copy of the repository.  With the
  rule removed, the copy is reported and the proof fails — a check that
  cannot fail proves nothing.

#### The example `.env` of the deployment folder configured nothing

- **`deploy/deploy-torvalds.sh.example.env` named two variables the
  agent does not read.**  `TORVALDS_CHAT_MODEL` and
  `TORVALDS_OLLAMA_BASE_URL` are the names the script used to write
  before they were corrected; the agent reads `TORVALDS_MODEL` and
  `TORVALDS_OLLAMA_HOST`.

  The example says "copy this file to .env and adjust values as
  needed", so copying it left the chat model and the Ollama endpoint
  unset — the agent fell back to its defaults, silently.

  The invariant **D8** caught exactly this in the `.env` the script
  writes, and never looked at the example.  It covers both files now,
  and the drift proof breaks the example as well: a check that has
  never failed proves nothing.

#### The private folder of the operator is never published

- **The home directory of the operator was published.**  The repository
  is public, and the home of the operator — the name of the account and
  the path that carries it — is private.  It was in the documentation,
  in the reports of the investigations, in the examples of the
  toolkits, in a test fixture and in the body of a pull request.

  It is written the way the documentation of a project writes it now:
  `~/.config/torvalds/config.toml` instead of the absolute path, and
  the name of the account is not written down at all.

- **The paths that have to work on the machine of the operator are
  computed, not written down.**  Three of them were literal paths, and
  they were wrong on every other machine:

  | | |
  |---|---|
  | `test_live_agent_hitl.py` | the directory of the file itself |
  | `investigate/context-window-proof/replay_the_operator_log.py` | `Path.home()` |
  | `agent-torvalds-cpp.py` | `os.path.expanduser`, with `TORVALDS_CPP_MODEL` |

  The model path of the C++ agent was `"${HOME}/..."` — a **shell**
  variable, in a Python file, where it is not expanded and never was.

- **The name of the account is taken from the environment.**  It was
  written down in the reports of the investigations, in the SSH harness
  of the MikroTik prototypes and in the path of the workspace on the
  external drive.

  | | |
  |---|---|
  | the reports | `$USER` |
  | `investigate/MikroTik-RouterOS/_proto_config.py` | `os.environ["USER"]`, with `getpass.getuser()` behind it |
  | `investigate/no-user-query-error/repro_live.py` | `os.environ["USER"]`, and `SOURCE_WORKSPACE` overrides it |

  A literal `$USER` is right in a shell and in a report.  In **Python**
  it is not expanded — it is a path that starts with a dollar sign — so
  the environment is read instead.  That is the same thing `$USER`
  means, and it is the reason the two are not written the same way.

- **The check is in the build.**  `tests/test_no_private_paths.py`
  looks for the **shape** of a home directory in every tracked file,
  and for the home of the machine the test runs on — **computed**,
  never written down.  It was proven against a leak: with a home in a
  tracked file, the check fails and names the file and the line.

  The generic placeholders — `/home/user/...` — are not a home of
  anybody and are left alone.

### Added

#### The configuration file — `~/.config/torvalds/config.toml`

- **The agent has a configuration file.**  It had forty-five environment
  variables and no file, and a shell profile is a poor home for
  forty-five settings: it is loaded into every shell, it is shared with
  every other program, and it cannot hold a comment that explains what a
  value is for.  The operator asked for it on 2026-10-29:

  > *"we do not have a torvalds config file let say i=under ~/.config
  > folder but I would like to introduce such folder with name 'torvalds'
  > and under this folder we can have a config"*

  The location follows the convention of the platform:

  | | |
  |---|---|
  | **Linux and the BSDs** | `~/.config/torvalds/config.toml` |
  | **macOS** | `~/Library/Application Support/torvalds/config.toml` |
  | **Windows** | `%APPDATA%` \ `torvalds` \ `config.toml` |

  `$XDG_CONFIG_HOME` is honoured on **every** platform when it is set — it
  is an explicit choice by the operator — and a **relative** path is
  ignored, the way the XDG standard says: a relative path would make the
  configuration of the agent depend on the directory it was started in.

  **Only the configuration file moves.**  What the agent produced — the
  chat history, the logs, the cache — stays where it is, on every
  system: moving it would break the sessions of everybody who already
  has one.

  The location is the **XDG** one — `$XDG_CONFIG_HOME`, or `~/.config` —
  and it completes the triad the project already keeps:

  | | |
  |---|---|
  | `~/.config/torvalds/config.toml` | the operator's **intent** |
  | `~/.torvalds/chat_manager.db` | what the agent **produced** |
  | `~/.torvalds/logs/` | what the agent **produced** |
  | `~/.cache/torvalds/agent_cache.json` | what the agent **produced** |

  The data does not move.  A database and a rotating log are not
  configuration, and moving the chat history would break the sessions of
  everybody who already has one.

- **The order of things is the one the project already used, with the
  file inserted underneath the environment variables:**

  ```
  flag  >  environment variable  >  config file  >  built-in default
  ```

  The file sits **below** the variables on purpose.  Every operator who
  has been running this agent has variables in their shell profile, and a
  file that outranked them would change the behaviour of every one of
  them the moment they upgraded — a different model, a different host,
  silently.  With the file underneath, an operator with no file sees **no
  change**, an operator with both keeps the variables winning, and the
  file becomes the *"set it once, in one place"* layer.

- **`components/config.py`** — the loader, the registry of the settings,
  the resolution and the provenance.  The format is **TOML**, read by
  `tomllib` from the standard library: no dependency, and a syntax error
  is a hard error with a line number — YAML, by contrast, turns a
  malformed document into `None`.

  | Section | What it holds |
  |---|---|
  | `[llm]` | the model, the host, the context window, the iterations, the timeout |
  | `[agent]` | the retriever, the events, the prompt injection, the context guard |
  | `[hitl]` | the human in the loop |
  | `[stats]` | the statistics |
  | `[logging]` | the level, the file, the rotation, the symlink |

- **Every setting reports where it came from.**  Four layers without
  provenance is a debugging nightmare: "why is my model X?" must have an
  answer.

- **`\config`** — the effective configuration, with the value that won
  and the layer it came from.  It works in the classic REPL (a table) and
  in the multi-window TUI (the document pane).

- **The agent writes the file for itself.**  When it starts and the file
  is not there, it creates the commented template — every setting of it is
  a comment, so **nothing changes about the way the agent runs**.  Only
  the default location is written to: a file the operator named with
  `TORVALDS_CONFIG` is theirs, and the agent does not create it.  An
  existing file is never overwritten, and a home directory that cannot be
  written to is a warning, not a failure.

- **`--write-default-config`** — writes a commented template with every
  setting, its default, the environment variable that overrides it and
  one line of explanation.

  The file is created with the mode `0600` — **at creation**, not chmod'ed
  afterwards, so there is no moment at which it is readable by every
  account on the box.  An **existing file is never overwritten**: the
  settings the operator wrote are worth more than a fresh copy of the
  defaults, so the command says so and stops.  A **symbolic link is never
  written through**.

- **A broken file never stops the agent.**  A missing file is the normal
  state of a fresh installation; a malformed one is a **warning** with
  the line and the column, and the defaults are used.  A typo is
  **reported** — a section the agent does not know, a setting it does
  not know, a value of the wrong type, a value outside the choices of
  the setting.  A setting the agent silently ignores is a setting the
  operator believes in and that does nothing.

- **The MikroTik configuration file falls back to the config directory.**
  `mikrotik_targets.yaml` was found in the **working directory only**,
  which meant it was found when the agent was started from the repository
  root and nowhere else.  The working directory is still the first place
  to look — the developer keeps working as before — and the configuration
  directory is the second.

  The **database toolkit keeps its behaviour**: its own verification
  proves that the library half is behaviour-neutral against the original
  script it was split out of, and a second search path is a difference
  that proof cannot accept.

### Fixed

#### The boolean environment variables did not agree with each other

- **`TORVALDS_HITL_ENABLED=1` disabled the human in the loop.**  The
  HITL flags were read with `== "true"` while every other boolean in the
  project was read with `in ("true", "1", "yes")` — so `1` meant *yes*
  everywhere and *no* in the HITL.  The values are read the same way
  now, and `1`, `yes` and `on` all mean *yes*.

- **A malformed integer environment variable killed the agent.**  The
  settings were read with `int(os.environ.get(...))` at import time, so
  `TORVALDS_MAX_ITERATIONS=abc` ended the run with a traceback.  A
  malformed value is now a **warning**, and the default is used.

#### The logging goes into a file, and it rotates

- **The log can be written into a file, rotated at a predefined size,
  with a symlink to the current log file next to the rotated ones.**  The
  operator asked for it on 2026-10-27:

  > *"I want be able to redirect logging into file, this solution must
  > have a posibility to rotare log when reaching current log file
  > predefined size. Inside directory we must have soft link to current
  > log file the files"*

  | Flag | Environment variable | Default |
  |---|---|---|
  | `--log-file PATH` | `TORVALDS_LOG_FILE` | *off* |
  | `--log-dir DIR` | `TORVALDS_LOG_DIR` | `~/.torvalds/logs` |
  | `--log-max-size SIZE` | `TORVALDS_LOG_MAX_SIZE` | `10MB` |
  | `--log-max-files N` | `TORVALDS_LOG_MAX_FILES` | `5` |
  | `--log-symlink NAME` | `TORVALDS_LOG_SYMLINK` | `<stem>-current.log` |

  The flag wins over the environment variable, and the environment
  variable wins over the default — the order the project already uses for
  `TORVALDS_OLLAMA_HOST`.

- **`components/file_logging.py`** — the handler, the size parser and the
  wiring.  The standard library only: `logging.handlers.RotatingFileHandler`
  does the rotation, and the subclass adds the symlink and the file mode.

  | | The stdlib handler | The subclass |
  |---|---|---|
  | Rotates at `maxBytes` | yes | yes |
  | Keeps `backupCount` generations | yes | yes |
  | The file is `0600` | no — `0666 & ~umask` | yes |
  | A symlink to the live file | no | yes |
  | The symlink heals itself | no | yes |

- **The symlink points at the *path* of the live log file, not at its
  inode.**  `doRollover()` renames `agent.log` to `agent.log.1` and
  reopens `agent.log` — the path does not change, only the file at it
  does.  The pointer is therefore valid at every moment and never has to
  be re-pointed.  It is created atomically (`os.replace`) and re-asserted
  after a rollover, so it heals itself.

- **The size limit is written the way an operator writes it** —
  `--log-max-size 10MB`, with `B`, `KB`, `MB` and `GB`.  An unknown unit
  is a **typo that is reported**: a log that never rotates because the
  size was not understood is the exact failure this feature exists to
  prevent, so the agent stops with a message instead of ignoring it.

- **The file logging is off by default**, and it is a **tee** — the
  stderr handler stays, so the operator still sees the output in the
  terminal while the file carries the history.  That was the operator's
  decision on 2026-10-29: *"no let him write to the stderr we can also
  redirect it into file under torvalds log directory"*.

- **A missing feature degrades, it never takes the agent down.**  A log
  directory that cannot be created, a log file that cannot be opened and
  a symlink that cannot be created each produce a warning, and the agent
  boots.  The two things that stop it are the two typos: a size that
  cannot be parsed, and `--log-max-files 0` — zero generations would mean
  no rotation at all, and the file would grow until the disk is full.

- **The dead `to_file` parameter of `agent-torvalds-mw.py` is gone.**  It
  had been there since the multi-window work, and no caller ever reached
  it.  It wrote to a plain `logging.FileHandler` — a handler that never
  rotates, so the file grew until the disk was full.  Both orchestrators
  now take the resolved configuration of `components/file_logging.py`.

- **`docs/logging.md`** — the rotation, the symlink, the file mode, the
  flags, the environment variables, and what degrades and what does not.

### Fixed

#### A `NameError` in the classic REPL of the multi-window agent

- **The log file announcement read a name that the function did not
  have.**  The multi-window agent has two modes — the classic REPL and
  the TUI — and the announcement of the log file was added to the REPL,
  where the resolved configuration was not a parameter.  The TUI path was
  never taken by a test, so nothing noticed, and the REPL would have
  crashed on its first run.

  `tests/test_no_undefined_globals.py` now reads the source of every
  function of both orchestrators and checks that every global it reads
  exists in its module.  It is a static check, so it covers the paths no
  test enters.

#### The L5 invariant had a hole

- **The check that the symlink cannot stop the logging passed when the
  handler was never installed.**  The check skipped the second half of
  the invariant when the handler was `None`, so a drift that turned the
  degradation of the pointer into the end of the file logging altogether
  was invisible.  The check now fails when the handler is missing, and
  the drift proof caught the drift it let through.

### Tests

- **`tests/test_file_logging.py`** — 52 tests: the size parser, the
  resolution, the handler, the degradation and the tee.
- **`tests/test_logging_cli.py`** — the five flags, their defaults and
  their environment variables, pinned next to `--log-level`.
- **`tests/test_multi_window_parity.py`** — the file-logging flags of the
  two orchestrators must not drift.
- **`tests/test_no_undefined_globals.py`** — a **static** check that every
  global a function reads exists in its module.  It closes the hole that
  let a `NameError` reach the classic REPL of the multi-window agent: the
  name was only read in that one mode, and no test entered it.
- **`investigate/logging-to-file/verify_implementation.py`** — the
  thirteen invariants of the investigation, run against the **shipped
  implementation** and not only against the prototype.
- **`investigate/logging-to-file/verify_implementation_catches_regressions.py`**
  — the proof that the harness catches seven deliberate drifts in the
  implementation.

### Documentation

#### The skills document said what the settings were, and not how to change them

- **`docs/skills.md` listed `skills.enabled`, `skills.dirs`,
  `skills.catalog_in_prompt` and `skills.body_token_limit` as a table of
  names.**  A name is not a command: the operator read them as things to
  run at a shell, and there is no `skills` command to run.  The document
  now says what they are — the **options** of the `[skills]` section of
  `~/.config/torvalds/config.toml` — and how they are changed: the
  environment variable, the file, or the one command that writes the
  file, `\config skills.body_token_limit 4000`.

- **One option, four names — and only the last one is a command.**  The
  document now tells the four apart: the line in the file
  (`body_token_limit`), the dotted name (`skills.body_token_limit`), the
  environment variable (`TORVALDS_SKILLS_BODY_TOKEN_LIMIT`) and the
  command (`\config skills.body_token_limit 4000`).  The recipes show the
  option, the line in the file and the command side by side, so the one
  that is **typed** is never mistaken for the one that is **read**.

- **The three layers and the moment of the change are written down.**
  The environment variable wins over the file, the file wins over the
  default, and the settings of the skills are read when the agent starts
  — so a change applies on the **next start**.  Four recipes are given:
  turn the feature off, look in one folder only, put the catalog in the
  prompt, raise the limit of the body.

- **A section on managing the skills was added.**  A skill is a file, not
  a command: it is added by making a folder with a `SKILL.md` in it,
  changed by editing that file, removed by deleting the folder, and
  overridden by a skill of the project with the same name.  The document
  also says where the agent announces the skills it found, that a broken
  skill is skipped rather than fatal, and how to list the skills of the
  machine from a shell — the same discovery, without a model and without
  a token.

#### How the agent carries a skill — the tools, and the price of the body

- **`docs/skills-in-the-agent.md` is new.**  It says what the agent does
  with a skill once it has one: where the two tools live, what the body of a
  skill costs, and when it is paid.

- **The retriever is asked twice per turn, and the second question is the
  name of the tool.**  `run_agent_step()` asks it with the question of the
  user — that is where the eight tools are picked — but `call_tool()` asks it
  with the **name** of the tool that is being called.  A retriever that
  matches on meaning does not match on a name, so a tool that is only in the
  retriever is not found when it is called.  A skill tool therefore has to be
  in `agent.tools`, which is how both orchestrators already build it.

- **The body of a skill is paid again by every request that follows.**
  `finalize()` writes the whole scratchpad into the memory of the session, so
  the body is carried along: on the request after the activation it was 85%
  of the prompt.  It leaves the prompt when the context guard drops it as the
  oldest turn of a conversation that has grown — round 18, on the synthetic
  growth of the probe.

- **The transient channel is measured, not shipped.**  A body dropped as soon
  as the model has read it pays off only when the run *continues* past the
  body; a run that ends with the body pays the same as without it.

- **`investigate/skills-in-function-agent/INVESTIGATION_REPORT.md`** holds the
  evidence, and
  **`investigate/skills-in-function-agent/probe_skills_in_function_agent.py`**
  the read-only probe that prints it.  The probe measures the transient
  channel in the two cases that differ — a run that ends with the body, and a
  run that continues past it.

#### The terminal after a privileged command

- **The operator reported that the terminal goes mute after a command
  that asked for the sudo password in a window**, and pointed at
  [pyinvoke/invoke#303](https://github.com/pyinvoke/invoke/issues/303) —
  the same defect in another project: the process that changed the
  terminal settings died in the middle of the question and never gave
  them back.

- **The question in a window does not damage the terminal.**  It was
  measured, in a pty of the probe's own: the echo is still on after a
  command that was escalated through `pkexec` and polkit.

- **The paths that ask on the terminal do.**  The `sudo` fallback (when
  there is no polkit agent to ask), the textual agent of `pkexec` (at a
  console, when no window answers), and the whiptail dialog of the APT
  toolkit all switch the **echo off** to read the password.  The agent
  kills the child when the timeout fires — with **SIGKILL**, which
  cannot be caught — and it kills only the shell, not the `sudo` behind
  it.  The terminal keeps the echo-off state, and the operator is left
  typing into a terminal that shows nothing.

  | Measurement | The echo afterwards |
  |---|---|
  | the question in a window (`pkexec` + polkit) | **on** |
  | the question on the terminal (`sudo -v`) | **OFF** |
  | the mechanism — a child that only switches the echo off | **OFF** |

- **The agent is the one that has to give the terminal back.**  The
  other two places in the repository that switch the terminal off — the
  masked password of `components/console_input_module.py` and the reader
  of `components/tui/input_reader.py` — give it back in a `finally`,
  with an `atexit` hook behind it.  The privilege path has neither: the
  agent never takes the terminal, so it cannot give it back.  This is
  the rule of invoke#303, whose fix upstream (0.12.2) was to tie the IO
  threads off *before* the exception is re-raised.

- **A mute terminal is baked into the baseline of the next run.**  The
  reader of the TUI captures the state of the terminal when it starts
  and restores *that* state when it stops — so a terminal that was
  already mute stays mute, and the state outlives the agent.

- **The evidence is in `investigate/privilege-terminal-echo/`.**  The
  probe (`probe_privilege_terminal.py`) runs five measurements against
  the real code of the repository, in a pty of its own, so it never
  touches the terminal of the operator.  Before the fix it exits **1** —
  *"the terminal was left mute"*.  The fix is proposed in
  `investigate/privilege-terminal-echo/PROPOSAL.md`, and it is in
  *"The terminal is given back after a privileged command"* above: the
  probe exits **0** now — *"the terminal was given back in every
  measurement"*.

- **After the fix:** `stty sane` is not needed any more.  It is still
  the answer for a terminal that was left mute by a `kill -9` of the
  agent — SIGKILL cannot be caught, and no program can answer for it.

#### The status lines of two reports were older than the merge

- **The reports of the TUI work still said that the work was not
  committed.**  Both of them — the terminal size and the session
  selection — carried *"not committed (Rule 2: awaiting the operator's
  approval)"*, and so did the README of the first.  The work was
  merged: PR #95 and PR #96 are in `master`.

  A status line is read by the next person who opens the report, and
  this one answered *"is this committed?"* with *"no, it waits for an
  approval that has already been given"*.  The line now says what is
  true: the operator approved the commit, and the fix is in `master`.

  | | |
  |---|---|
  | `investigate/tui-selection-and-flicker/IMPLEMENTATION_REPORT.md` | PR #95, `58f7c26` |
  | `investigate/tui-selection-and-flicker/README.md` | PR #95, `58f7c26` |
  | `investigate/tui-session-selection/IMPLEMENTATION_REPORT.md` | PR #96, `a08693c` |

### Tests

#### The keys of the terminal were lost when the reader started late

- **The gate of PR #105 went red on three tests of the command bar.**
  `test_the_enter_key_is_still_the_enter_key`,
  `test_the_reader_hands_over_the_paste_in_one_piece` and
  `test_a_paste_that_never_closes_is_given_up_on` all reported an empty
  list of keys on the CI runner — and passed on every machine that was
  not busy.

- **The reason was a race in the test itself, not in the reader.**  The
  helper types into a pseudo-terminal after a fixed sleep of 1.2 seconds.
  The reader in the child has to import the whole `components.tui`
  package before it puts the terminal into cbreak mode, and that import
  takes longer than 1.2 seconds on a loaded runner.  A byte that is typed
  before the terminal is in cbreak mode is a line of text for the
  terminal, and `tty.setcbreak()` throws the pending input away
  (`TCSAFLUSH`) — so the keys were typed into a terminal that discarded
  them, and the reader reported nothing at all.

- **The keys are typed when the reader is ready.**  The child says
  `READY` after `r.start()`, and the parent waits for it before it types.
  The wait is bounded, so a child that never comes cannot hang the test.

- **The reader itself is not changed.**  A terminal that throws the
  pending input away when the TUI starts is the right behaviour — the
  keys that were typed before the TUI came must not fire the commands of
  the TUI.

- **The evidence:** `tests/test_tui_multiline_input.py` — 45 tests — and
  the new `test_the_keys_survive_a_reader_that_starts_late`, which makes
  the reader start two seconds late and asks whether the key still
  arrives.  The gate of the repository stays green: 40 known failures, 0
  new, 0 fixed.

### Changed

#### The rule of the privacy is one rule

- **The operator chose on 2026-11-23** between three ways to hold the rule
  of the privacy: leave the two rules as they are, reword the first one as
  a sub-clause of the second one, or **merge them into one**.  The choice
  was the third one.

- **Rule 6 and Rule 8 are one rule now — Rule 7**, *Never expose a user
  path to anything outside the machine*.  Rule 6 forbade the private
  folder of the operator; Rule 8 forbade every user path of the machine.
  They were one contract in two halves, and the halves had drifted: the
  shapes of a home were written down **twice** — in
  `tests/test_no_private_paths.py` and in `scripts/check_no_user_paths.py`
  — and a pattern changed in one of them left the other one behind.  The
  rule that is left is the **stronger** one, and it carries what Rule 6 had
  and Rule 8 did not: the **push-time procedure** (the agent reads the
  staged content, the commit message and the body of the pull request
  before it pushes, and it reports what it found), the **published form**
  of the paths of the product itself, and the **first statement** of the
  operator, from 2026-10-29.

- **The rules are numbered without a gap**: 1 — the working copy, 2 — the
  approval of a commit, 3 — the diff before a commit, 4 — the confirmation
  of a destructive operation, 5 — the timeout of a question, 6 — the
  persistence of these rules, 7 — the privacy of every user path.  The
  references to the old number were followed: the checker, the test, the
  workflow and the CI document name Rule 7 now.

- **The old test is gone** — `tests/test_no_private_paths.py`.  The checker
  of Rule 7 covers it: it reads the same shapes, it accepts the same
  placeholders and it adds three of its own (`account`, `operator`,
  `the-operator`), and it finds the home of the machine it runs on.  One
  check, one place to maintain.

- **The test that holds the rule to itself reads the title of the rule,
  not its number** — `tests/test_no_user_paths.py`.  A number is the one
  part of a rule that a renumbering breaks; the title is what a reader
  needs.


#### The local skills of a project live under a folder of the agent

- **The operator said on 2026-12-01** that a third-party project may
  carry a `skills` folder of its own, and that the folder of the agent
  should therefore live under a path of its own:

  > *based on this assumption "that the third-party project may have a
  > skills folder" it make sence to utilyse some different path for
  > agent-torvalds local skils folder, for example .torvalds/skils
  > instead just a skils/*

- **The two folders were the same folder.**  The procedures of a project
  lived in `<project>/skills`, and that folder was **local** — it is
  kept out of git, and the rule that keeps it out of git cannot hold for
  a repository that **tracks** the folder.  A third-party repository
  that ships procedures of its own keeps them under that name, and the
  agent was therefore reading the procedures of the repository as if
  they were its own, and writing its own copies into the folder the
  repository owns.

- **The folder of the agent is named after the agent.**  The local
  procedures of a project live in `<project>/.torvalds/skills` — the
  name the agent already uses for its own folder on the machine of the
  operator (`~/.torvalds/`).  The two folders of a project are apart:

  | folder | what it holds | tracked? |
  |---|---|---|
  | `<project>/skills/` | the procedures the **repository** ships | **it belongs to the repository** — the agent never writes into it |
  | `<project>/.torvalds/skills/` | the procedures of **this** machine | **no** — the folder is local, and it is kept out of git |

- **Both are read, and the local one wins.**  The roots carry the
  priority, and there are five of them now: the assets of the agent, the
  skills of the operator, the packs of the `skills.dirs` setting, the
  folder the project owns, and the local folder of the project.  The
  procedures of a third-party repository are found as before — and the
  copy of the agent overrides them.

- **The folder of the older layout is moved.**  A project that was
  worked in carries the procedures of its operator in `<project>/skills`,
  and the repository **ignored** that folder — the mark of the folder of
  the agent.  The start-up moves it into `.torvalds/skills`, and says
  so.  A folder that the repository **tracks** is left alone: it belongs
  to the repository.  So is a folder that the repository does not ignore:
  that one was never the folder of the agent.

- **The evidence:** `tests/test_project_skills_dir.py` — the folder of the
  agent, the rule that keeps it local, the folder the project owns, and
  the move of the older layout; and `tests/test_skills.py` — the five
  roots, the priority between them, and the copy that is written into
  `.torvalds/skills`.  The gate of the repository stays green: 40 known
  failures, 0 new, 0 fixed.


### Fixed

#### The document pane did not re-render its content when it grew

- **The operator reported on 2026-11-25** that the *Markdown Document
  Viewer* did not update its content when its width changed after closing
  both the workflow and the telemetry window.

- **The content was wrapped to a guess.**  The pane renders its content
  twice — once as Markdown into a console of its own, and once as the
  panel that goes into the layout — and the first render was told the
  width of the **terminal** and not the width of the **pane**:

  ```python
  estimated_width = max(40, int(self.console.width * 0.62))
  ```

  The number was 62 % of the width of the terminal, and it knew nothing
  about the sidebar.  The layout divides the body 65/35, and when the
  operator closes both panes of the sidebar the sidebar leaves the layout
  and the document pane takes the whole of the body.  The pane grew; the
  width the text was wrapped at did not: at a terminal of 120 columns the
  pane offered 116 cells of content and the answer was wrapped at 74 —
  **42 cells of the pane stood empty**.  The guess was off by a cell the
  wrong way as well, at 80 columns: the content was wider than the area
  it was shown in, and Rich folded the last cell of the line onto the
  next one.

- **The pane is told how wide it is.**  `document_pane_width()` in
  `components/tui/layout_manager.py` is the number of cells the document
  pane has on the screen — computed with the same division Rich uses for
  the body, and the whole width of the terminal when the sidebar has left
  the layout.  The rule that the sidebar is on the screen while it has a
  pane is a rule of its own now (`sidebar_is_visible()`), and the
  application tells the pane its width the way it tells the progress pane
  and the telemetry pane theirs.  The scroll follows the content that was
  re-wrapped: the operator who was at the end of the document is at the
  end of it again, and not on its last line alone.

- **The evidence:** `tests/test_tui_document_pane_width.py` — 11 tests.
  They measure the width of the pane against the width its content is
  wrapped at, with the sidebar and without it: the column of nothing at
  the right of the pane is gone at every width, from 80 columns to 200.
  The gate of the repository stays green: 40 known failures, 0 new, 0
  fixed.

### Documentation

#### The deployment guide says how to reach an MCP server

- **The guide** — `DEPLOYMENT.md` gained a section on the MCP toolkit: the
  file of the servers and where it lives on every platform, the fields of
  the file, the three transports, and the two facts that decide whether the
  tools of a server are found — the `description` of the server and the
  `tool_search` flag.

- **The verification** — a new step in *Verify the Full Chain* says which
  servers answer and how many tools each of them offers.  It is a read-only
  probe: it connects to the servers of the file and prints what it found.

- **The troubleshooting** — three rows for the MCP toolkit: the agent has no
  MCP tools, a server does not answer, and the model does not find the tools
  of a server.

- **The wiki** — the *Configuration* page carries the file of the servers and
  the fields, and the *Deployment* page says that the deployment script does
  **not** create it: the file is optional, and its absence is the "off"
  state.

- **The evidence** — the probe of the verification step was run against a
  mock server and against a server that is not running: the first answered
  with its tools, the second was reported as a failure, and the agent booted
  either way.


## [1.0.0] - 2026-10-29

### Added

#### The unified project loading API

- **NEW: `load_project()` unified project loading API** — transparently handles both existing workspaces (loads from `.agentworkspace.json`) and new project discovery (creates workspace, scans, detects, and registers)
- **Unified Entry Point**: Single method to load projects regardless of whether a workspace already exists
- **Two Loading Modes**:
  - `existing_workspace`: Loads project from existing `.agentworkspace.json` config
  - `new_workspace`: Creates workspace, scans directory, auto-detects type, and registers project
- **Smart Project Resolution**: Supports lookup by `project_name` or automatic path matching
- **Standardized Results**: Returns consistent dictionary structure with `status`, `method`, `workspace_path`, and full `project` metadata
- **Fallback Handling**: Gracefully falls back to first project when no exact path match is found in existing workspaces
- **Force Mode**: Supports `force=True` to register projects even when type detection is ambiguous

#### The deployment scripts have a home of their own

- **`deploy/`** — the dedicated folder for the deployment scripts.  The
  script used to live in `investigate/deployment-script/`, next to the
  report that described it, which is the wrong home for it:
  `investigate/` holds the *record* of a piece of work, and the
  implementations that came out of it live in their own place — the
  toolkits under `toolkits/`, the chat manager under `chat_manager/`, the
  deployment scripts here.  The investigation documents stayed where
  they were.

  | Path | What it is |
  |---|---|
  | `deploy/deploy-torvalds.sh` | The deployment script, moved |
  | `deploy/deploy-torvalds.sh.example.env` | The example environment file, moved |
  | `deploy/README.md` | What the folder holds, and how to use it |
  | `deploy/tests/` | The folder's contract harness, and the proof that it catches deliberate breakage |

- **`deploy/tests/verify_deploy_layout.py`** — eleven invariants that
  hold the folder and the script to their contract, and
  **`deploy/tests/verify_harness_catches_regressions.py`** — the proof
  that the harness catches eleven deliberate drifts, one per invariant.
  Both run under pytest as well.

#### The prompt in the debug log is readable

- **The context window is logged at the `INFO` level.**  The size of
  the model's context window is written to the log when the agent
  starts, together with the place the number came from:

  ```console
  2026-10-27 21:24:03,517 [INFO] components.ollama_config: Context window: 8192 tokens — the running model (/api/ps)
  ```

  The number is the window the **server** uses — not the maximum the
  model advertises.  The two are often very different: the agent's
  model advertises 262144 tokens, and the server runs it with 8192.  A
  prompt that exceeds the real window is truncated from the front by
  the server, which drops the user request and makes the model
  template fail with "No user query found in messages.".

  The source is named in the log line, because a number on its own
  does not say whether it is the window the server really uses.  The
  sources are tried in this order: `TORVALDS_CONTEXT_LENGTH`, the
  running model (`/api/ps`), `PARAMETER num_ctx` in the Modelfile,
  and finally the maximum the model advertises.

- **The context guard logs the budget it works with.**  With
  `--context-guard-on` the agent writes the window and the part of it
  the prompt may take:

  ```console
  2026-10-27 21:24:03,601 [INFO] components.hitl_agent: Context guard: the context window is 8192 tokens — the prompt may use 6554 of them.
  ```

- **`investigate/context-window-proof/`** — the proof that the reported
  window is the server's and not the model's advertisement: four
  invariants, and a second script that proves the harness catches four
  deliberate drifts.

#### The prompt in the debug log is readable

- **`components/chat_message.py`** - the rendering: `to_string()` for
  one message, `to_strings()` for a whole prompt.  `ChatMessage` is a
  class of the LlamaIndex framework, so the rendering is a function of
  this project rather than a method of the framework's class.
- **`tests/test_chat_message.py`** - 26 tests.
- **`investigate/chat-message-debug/verify_chat_message.py`** - the
  verification harness: four invariants, written against the public
  behaviour (the log records and the state).  The second script in that
  folder proves the harness catches four deliberate drifts.

#### The context guard is optional

- **`--context-guard-on`** — the command line switch, in `agent-torvalds.py`
  and in `agent-torvalds-mw.py`.  The startup banner reports the effective
  state ("Context guard: enabled" / "disabled").

- **`TORVALDS_CONTEXT_GUARD`** — the environment variable, for the runs
  that are started by something else (a service, a script).  It accepts
  `true`, `1` and `yes`, like the other feature flags.

- **`tests/test_context_guard_toggle.py`** — the tests that pin the switch:
  the guard stands down by default, the prompt grows past the context
  window when it does, the prompt is trimmed and keeps the user request
  when the guard is on, and the flag and the environment variable turn it
  on.

#### The data analysis toolkit is a module

- **`toolkits/data-analysis-toolkit/`** — the package, with a `README.md`, a
  `py.typed` marker and a `pyproject.toml` for a standalone install
  (`pip install ./toolkits/data-analysis-toolkit`).  The distribution depends
  on `pandas` and `numpy`; the adapter is an extra
  (`data-analysis-toolkit[agent]`).

- **`toolkits/data-analysis-toolkit/tests/`** — the test suite, 94 tests.  The
  suite that used to live at `tests/test_data_analysis_toolkit.py` moved with
  the toolkit and was extended: the error contract of all thirteen operations,
  the tool surface and its order are now pinned.

- **`toolkits/data-analysis-toolkit/tests/test_package_layout.py`** — the layout
  contract, 33 checks: the flat layout, the relative imports, the alias, the
  LlamaIndex boundary, the dependency profile of the library half, the
  thirteen-tool surface and the fact that no call site imports the old module
  name any more.

- **`toolkits/data-analysis-toolkit/tests/test_split_verification.py`** — the
  test of the mechanical check, driven with fourteen deliberate drifts: a
  reworded tool description, a dropped docstring, a changed body, a changed
  parameter default, two operations swapped, a LlamaIndex import in the
  library half, a tool that went missing, an operation that went missing, a
  lost module-level logger, a lost dependency, an unexpected one, a lost
  numpy import, the tool registry in the wrong half and a dependency the
  original did not have.

- **`investigate/data-analysis-toolkit-module/verify_split.py`** — the mechanical
  check: it compares the *committed* original with the new files, by AST, and
  fails on a changed signature, a changed docstring, a changed body, a changed
  order, a changed tool description, a lost module-level logger, a changed
  dependency profile, a lost pandas or numpy import or a LlamaIndex import in
  the wrong half.  The original is **found, not assumed**: a named ref that
  still carries the file, and otherwise the parent of the commit that deleted
  it, so the check also works in a CI checkout with a detached HEAD.

- **`investigate/data-analysis-toolkit-module/verify_optional_dependency.py`** —
  the measurement of what a missing `pandas` does: with `pandas` blocked at
  the import machinery, the agent still boots.

- **`investigate/data-analysis-toolkit-module/dump_tool_menu.py`** — the tool
  menu dump, so the menu of this tree and the menu of `master` can be
  compared byte for byte.

- **`investigate/data-analysis-toolkit-module/REPORT_data_analysis_toolkit_module.md`**
  — the report: what was implemented, and why.

#### The Excel toolkit is a module

- **`toolkits/xlsx-toolkit/`** — the package, with a `README.md`, a `py.typed`
  marker and a `pyproject.toml` for a standalone install
  (`pip install ./toolkits/xlsx-toolkit`).  The distribution depends on
  `openpyxl`; the adapter is an extra (`xlsx-toolkit[agent]`).

- **`toolkits/xlsx-toolkit/tests/`** — the test suite, 95 tests.  The suite
  that used to live at `tests/test_xlsx_toolkit.py` moved with the toolkit and
  was extended: the error contract of all nine operations, the tool surface and
  its order are now pinned.

- **`toolkits/xlsx-toolkit/tests/test_package_layout.py`** — the layout contract,
  33 checks: the flat layout, the relative imports, the alias, the LlamaIndex
  boundary, the dependency profile of the library half, the nine-tool surface
  and the fact that no call site imports the old module name any more.

- **`toolkits/xlsx-toolkit/tests/test_split_verification.py`** — the test of the
  mechanical check, driven with twelve deliberate drifts: a reworded tool
  description, a dropped docstring, a changed body, a changed parameter
  default, two operations swapped, a LlamaIndex import in the library half, a
  tool that went missing, an operation that went missing, a lost module-level
  logger, a lost dependency, an unexpected one and a lost openpyxl import.

- **`investigate/xlsx-toolkit-module/verify_split.py`** — the mechanical check: it
  compares the *committed* original with the new files, by AST, and fails on a
  changed signature, a changed docstring, a changed body, a changed order, a
  changed tool description, a lost module-level logger, a changed dependency
  profile, a lost openpyxl import or a LlamaIndex import in the wrong half.
  The original is **found, not assumed**: a named ref that still carries the
  file, and otherwise the parent of the commit that deleted it, so the check
  also works in a CI checkout with a detached HEAD.

- **`investigate/xlsx-toolkit-module/REPORT_xlsx_toolkit_module.md`** — the report:
  what was implemented, and why.

#### The database toolkit is a module

- **`toolkits/db-toolkit/`** — the package, with a `README.md`, a `py.typed`
  marker and a `pyproject.toml` for a standalone install
  (`pip install ./toolkits/db-toolkit`).  The distribution depends on the two
  drivers and on `PyYAML`; the adapter is an extra (`db-toolkit[agent]`).

- **`toolkits/db-toolkit/tests/`** — the test suite, 85 tests.  The toolkit had
  **no** test suite before this change; the one that came with it is
  **offline** — it drives the operations through a stubbed `psycopg2` and a
  stubbed `mysql.connector`, so it needs no database server.

- **`toolkits/db-toolkit/tests/test_package_layout.py`** — the layout contract,
  34 checks: the flat layout, the relative imports, the alias, the LlamaIndex
  boundary, the dependency profile of the library half, the two-tool surface,
  the import-time configuration load, and the fact that no call site imports
  the old module name any more.

- **`toolkits/db-toolkit/tests/test_split_verification.py`** — the test of the
  mechanical check, driven with eleven deliberate drifts: a reworded tool
  description, a dropped docstring, a changed body, two operations swapped, a
  LlamaIndex import in the library half, a tool that went missing, an
  operation that went missing, a lost module-level logger, a lost import-time
  configuration load, a lost dependency and an unexpected one.

- **`investigate/db-toolkit-module/verify_split.py`** — the mechanical check: it
  compares the *committed* original with the new files, by AST, and fails on a
  changed signature, a changed docstring, a changed body, a changed order, a
  changed tool description, a lost module-level logger, a lost import-time
  configuration load, a changed dependency profile or a LlamaIndex import in
  the wrong half.  The original is **found, not assumed**: a named ref that
  still carries the file, and otherwise the parent of the commit that deleted
  it, so the check also works in a CI checkout with a detached HEAD.

- **`investigate/db-toolkit-module/REPORT_db_toolkit_module.md`** — the report:
  what was implemented, and why.

- **`conftest.py`** — the session-wide test preparation.  The toolkit reads its
  configuration file at import time, so the file has to be in the working
  directory before anything imports it; the conftest puts it there when it is
  missing and removes it again when the session ends.

#### The Windows toolkit is a module

- **`toolkits/windows-toolkit/`** — the package, with a `README.md`, a `py.typed` marker
  and a `pyproject.toml` for a standalone install
  (`pip install ./toolkits/windows-toolkit`).  The distribution has no
  dependency; the adapter is an extra (`windows-toolkit[agent]`).

- **`toolkits/windows-toolkit/tests/`** — the test suite, 87 tests.  The toolkit
  had **no** test suite before this change; the one that came with it is
  platform-independent — it drives the operations through a stubbed
  `subprocess.run`, so it needs neither Windows nor a PowerShell installation.

- **`toolkits/windows-toolkit/tests/test_package_layout.py`** — the layout contract,
  30 checks: the flat layout, the relative imports, the alias, the LlamaIndex
  boundary, the dependency profile of the library half, the six-tool surface, and
  the fact that no call site imports the old module name any more.

- **`toolkits/windows-toolkit/tests/test_split_verification.py`** — the test of the
  mechanical check, driven with nine deliberate drifts: a reworded tool
  description, a changed parameter default, a dropped docstring, a changed body,
  two operations swapped, a LlamaIndex import in the library half, a tool that
  went missing, an operation that went missing, and a lost module-level logger.

- **`investigate/windows-toolkit-module/verify_split.py`** — the mechanical check: it
  compares the *committed* original with the new files, by AST, and fails on a
  changed signature, a changed docstring, a changed body, a changed order, a
  changed tool description, a lost module-level logger or a LlamaIndex import in
  the wrong half.  The original is **found, not assumed**: a named ref that still
  carries the file, and otherwise the parent of the commit that deleted it, so the
  check also works in a CI checkout with a detached HEAD.

- **`investigate/windows-toolkit-module/REPORT_windows_toolkit_module.md`** — the
  report: what was implemented, and why.

#### The APT toolkit is a module

- **`toolkits/apt-toolkit/`** — the package, with a `README.md`, a `py.typed` marker
  and a `pyproject.toml` for a standalone install
  (`pip install ./toolkits/apt-toolkit`).  The distribution depends on `rich`; the
  adapter is an extra (`apt-toolkit[agent]`).

- **`toolkits/apt-toolkit/tests/`** — the test suite, 101 tests.  The 48 tests the
  toolkit already had moved with it, and two new files were added: the layout
  contract (37 checks) and the test of the split-verification script (16 tests).

- **`toolkits/apt-toolkit/tests/test_package_layout.py`** — the layout contract, 37
  checks: the flat layout, the relative imports, the alias, the LlamaIndex
  boundary, the dependency profile of the library half, the ten-tool surface, the
  command-line interface, and the fact that no call site imports the old module
  name any more.

- **`toolkits/apt-toolkit/tests/test_split_verification.py`** — the test of the
  mechanical check, driven with twelve deliberate drifts: a reworded tool
  description, a changed parameter default, a dropped docstring, a changed body,
  two operations swapped, a LlamaIndex import in the library half, a tool that
  went missing, an operation that went missing, a reworded command-line option,
  narrowed command-line choices, a reworded command-line message and a dropped
  command-line option.

- **`investigate/apt-toolkit-module/verify_split.py`** — the mechanical check: it
  compares the *committed* original with the new files, by AST, and fails on a
  changed signature, a changed docstring, a changed body, a changed order, a
  changed tool description, a changed command-line interface or a LlamaIndex
  import in the wrong half.  The original is **found, not assumed**: a named ref
  that still carries the file, and otherwise the parent of the commit that deleted
  it, so the check also works in a CI checkout with a detached HEAD.  It compares
  the **section headers** of the module as well — they are the reader's map of
  the file, and the first cut of the split lost every one of them.

- **`investigate/apt-toolkit-module/REPORT_apt_toolkit_module.md`** — the report:
  what was implemented, and why.

#### The Linux toolkit is a module

- **`toolkits/linux-toolkit/`** — the package, with a `README.md`, a `py.typed` marker
  and a `pyproject.toml` for a standalone install
  (`pip install ./toolkits/linux-toolkit`).  The distribution depends on the standard
  library and on nothing else; the adapter is an extra (`linux-toolkit[agent]`).

- **`toolkits/linux-toolkit/tests/`** — the test suite, 78 tests.  The eleven tests
  the toolkit already had moved with it, and the suite was extended to cover the
  error contract of every operation: a failure is *reported*, never raised.  Three
  of the new tests pin behaviour that is easy to get wrong: `shell=False` treats the
  command as a *path*, a command that writes to `stderr` may still have succeeded,
  and `run_command_with_env` has a hard-coded 30 second timeout.

- **`toolkits/linux-toolkit/tests/test_package_layout.py`** — the layout contract, 31
  checks: the flat layout, the relative imports, the alias, the LlamaIndex
  boundary, the dependency profile of the library half, the six-tool surface, and
  the fact that no call site imports the old module name any more.

- **`toolkits/linux-toolkit/tests/test_split_verification.py`** — the test of the
  mechanical check, driven with seven deliberate drifts: a reworded tool
  description, a changed parameter default, a dropped docstring, a changed body,
  two operations swapped, a LlamaIndex import in the library half, and a tool that
  went missing.  A check that has never failed proves nothing.

- **`investigate/linux-toolkit-module/verify_split.py`** — the mechanical check that
  the split moved everything verbatim: the operation names, their order, their
  signatures, their docstrings, their bodies, and the tool names, their order and
  their descriptions, compared against the committed original by AST.

#### The OS toolkit is a module

- **`toolkits/os-toolkit/`** — the package, with a `README.md`, a `py.typed` marker
  and a `pyproject.toml` for a standalone install
  (`pip install ./toolkits/os-toolkit`).  The distribution depends on the standard
  library and on nothing else; the adapter is an extra (`os-toolkit[agent]`).

- **`toolkits/os-toolkit/tests/`** — the test suite, 69 tests.  The seventeen tests
  the toolkit already had moved with it, and the suite was extended to cover the
  error contract of every operation: a failure is *reported*, never raised.

- **`toolkits/os-toolkit/tests/test_package_layout.py`** — the layout contract, 28
  checks: the flat layout, the relative imports, the alias, the LlamaIndex
  boundary, the dependency profile of the library half and the eleven-tool surface.

- **`investigate/os-toolkit-module/verify_split.py`** — the mechanical check that
  the split moved everything verbatim: the operation names, their order, their
  signatures, their docstrings, their bodies, and the tool names, their order and
  their descriptions, compared against the committed original by AST.

#### The GitHub toolkit is a module

- **`toolkits/github-toolkit/`** — the package, with a `README.md`, a `py.typed` marker
  and a `pyproject.toml` for a standalone install
  (`pip install ./toolkits/github-toolkit`).  The distribution depends on `requests`
  and on nothing else; the adapter is an extra (`github-toolkit[agent]`).

- **A test suite for the GitHub toolkit.**  It is the first toolkit of the
  "every toolkit is a module" refactoring that arrived **without** tests, so moving
  it would have been an entirely unverified refactoring.  The suite — 95 tests —
  pins the behaviour of every operation: the token resolution, the headers, the
  status-code mapping, the error contract and the payload of all thirteen tools.  It
  is **offline**: `requests` is stubbed at the transport boundary and the GitHub CLI
  is stubbed too, so no test reaches `api.github.com` and no test needs a token.

- **`toolkits/github-toolkit/tests/test_package_layout.py`** — the layout contract,
  25 checks: the flat layout, the relative imports, the alias, the LlamaIndex
  boundary, the dependency profile of the library half and the thirteen-tool surface.

- **The adapter re-exports the 13 GitHub functions**, so a star import keeps working
  the way it did when the toolkit was a single module.

#### The Git toolkit is a module

- **`toolkits/git-toolkit/`** — the package, with a `README.md`, a `py.typed` marker and a
  `pyproject.toml` for a standalone install (`pip install ./toolkits/git-toolkit`).  The
  distribution depends on `pygit2` and on nothing else; the adapter is an extra
  (`git-toolkit[agent]`).

- **A layout contract for the toolkit.**  `toolkits/git-toolkit/tests/test_package_layout.py`
  is new — 24 checks that pin the layout, the relative imports, the import alias, the
  LlamaIndex boundary and the dependency profile of the library half, so the package
  cannot drift back to a loose module at the root.

- **`toolkits/git-toolkit/tests/test_operations.py`** — the test suite, moved out of
  `tests/test_git_toolkit.py` and switched to relative imports.

- **The Git toolkit joined the alias contract.**  `tests/test_toolkit_alias_contract.py`
  now covers it, so the alias is a literal, the submodules resolve to one object, and
  `import toolkits` still does not import LlamaIndex.

#### The math toolkit is a module

- **`toolkits/math-toolkit/`** — the package, with a `README.md`, a `py.typed` marker and a
  `pyproject.toml` for a standalone install (`pip install ./toolkits/math-toolkit`).  The
  distribution has **no** third-party dependency: the library half is pure standard library,
  and the adapter is an extra (`math-toolkit[agent]`).

- **A layout contract for the toolkit.**  `toolkits/math-toolkit/tests/test_package_layout.py`
  is new — 18 checks that pin the layout, the relative imports, the import alias and the
  LlamaIndex boundary, so the package cannot drift back to a loose module at the root.

- **`toolkits/math-toolkit/tests/test_operations.py`** — the test suite, moved out of
  `tests/test_math_toolkit.py` and switched to relative imports.

- **The math toolkit joined the alias contract.**  `tests/test_toolkit_alias_contract.py`
  now covers it, so the alias is a literal, the submodules resolve to one object, and
  `import toolkits` still does not import LlamaIndex.

#### The legacy chat memory is gone

- **`chat_manager.startup.get_memory_buffer()`.**  Returns the memory buffer for the active
  session, and falls back to an in-memory buffer when the manager is not up — so the
  orchestrators can call it unguarded and always have a usable memory.

  `chat_manager.startup.get_in_memory_buffer()` is the in-memory buffer on its own.  Both are
  cached process-wide, so every caller sees the same conversation.

- **A regression test for the outage path.**  `chat_manager/tests/test_startup_memory.py` pins
  the behaviour the removal rests on: with the primary database unreachable the manager still
  comes up completely — user, sessions, active session — and the buffer is bound to that
  active session.

#### The chat history survives a database outage

- **The metadata layer now has a local fallback.**  When the primary
  database cannot be reached, `CustomDBConnector` retries against a local
  SQLite file (`~/.torvalds/chat_manager.db` by default) and records the
  degradation.  This is the same shape of degradation the message backend
  already had, and it removes the last reason the legacy single-key chat
  memory had to stay in the code: the manager now covers both "PostgreSQL
  up" (full features) and "PostgreSQL down" (degraded but complete).

  Everything the manager does keeps working on the fallback — user
  identification and provisioning, the session lifecycle, the active
  session and the user's settings.  The only thing it loses is *sharing*:
  the history lives in one local file instead of the shared database.

  | Variable | Default | Description |
  |----------|---------|-------------|
  | `TORVALDS_STORAGE_FALLBACK_URI` | `sqlite:///~/.torvalds/chat_manager.db` | The local database used when the primary one cannot be reached. |
  | `TORVALDS_STORAGE_FALLBACK` | *(enabled)* | Set to `off` / `none` / `no` / `0` / `false` to switch the fallback off. |

  The directory is created automatically.  The URI can also be passed
  directly: `CustomDBConnector(connection_uri=…, fallback_uri=…)` and
  `ChatHistoryManager(…, fallback_uri=…)` — an empty string switches the
  fallback off.

- **The degradation is reported, not hidden.**  `connector.is_degraded`,
  `connector.active_uri` and `connector.degradation_reason` describe what
  is going on; `manager.is_degraded` and `manager.storage_mode`
  (`primary` / `fallback` / `unavailable`) do the same one level up.  Both
  orchestrators print a yellow notice at startup, and `\chat-info` shows
  a `Storage:` line.

#### The user can finally change their own settings

- **A user-settings API in the `chat_manager` module.**
  `ChatHistoryManager.get_user_settings()` returns an immutable
  `UserSettings` snapshot of the current user's preferences, and
  `ChatHistoryManager.update_user_settings(**changes)` validates,
  persists and applies a change.  The values are validated **before**
  anything is written, so a bad value never leaves the settings
  half-updated.  A convenience wrapper,
  `ChatHistoryManager.set_chat_token_limit(limit)`, covers the one
  setting that changes most often.  The new `chat_manager/settings.py`
  module is the single source of truth for the settings, their ranges
  and their validation; `UserSettings`, `SettingSpec`, `SettingError`
  and the `DEFAULT_/MIN_/MAX_CHAT_TOKEN_LIMIT` constants are exported
  from the package root.
- **A `\chat-user` command over the user's own configuration.** It is
  dispatched by the same `\chat-*` layer as every other chat command —
  before the LLM is invoked, so it costs no tokens and the model cannot
  trigger it — and it is declared in `components/command_registry.py`,
  so `\help` lists it in both orchestrators.

  | Command | Description |
  |---------|-------------|
  | `\chat-user` | Show every setting and its value. |
  | `\chat-user get <key>` | Show one setting. |
  | `\chat-user set <key> <value>` | Change one setting. |
  | `\chat-user help` | List the settings, their ranges and their usage. |

  The multi-window agent renders the settings as a Markdown table
  (`components/tui/chat_history_view.py`), so the TUI and the classic
  REPL show the same thing.

#### The toolkits own their adapters

- **Seven new contract tests** — the adapter is reachable through the alias
  and resolves to one module object; `import toolkits` does not drag
  LlamaIndex into the process; the library half of the package keeps its
  LlamaIndex-free rule, with the adapter as the single named exception.
- **Three new rows in `verify_layout_contract.py`** (R1b, R1c, R4) and
  **four new tests** in the package-local layout suite.
- **New report**: `investigate/toolkit-adapter-location/REPORT_toolkit_adapter_location.md`.

#### A timeout the model can see

- **New regression tests**: `tests/test_hitl_timeout_policy.py` — six tests
  against the real agent, the real consumer and the real input module; only
  the human is a double. Two of them fail without the fix.
- **New harness**: `investigate/hitl-timeout-policy/verify_timeout_policy.py`
  — 11 checks of the operator's rule; 9/11 before the fix, 11/11 after.
- **New report**: `investigate/hitl-timeout-policy/REPORT_timeout_policy.md`.
- **The timeout rule** in `DEVELOPMENT_RULES.md`: how the agent waits for
  the operator, and what it may do when the wait ends.

#### Continuous integration

- **A CI workflow that runs the test suite** — `.github/workflows/tests.yml`
  runs on every push to `master` and on every pull request, on
  `ubuntu-latest` with Python 3.12. The failure list is uploaded as the
  artifact `pytest-failures` when the build is red.
- **`scripts/ci_test_gate.py` — the CI test gate.** The suite carries 77
  known failures, so a plain `pytest` run is always red and a workflow
  built on it would be noise. The gate compares the failures with a
  committed baseline and fails the build **only when a failure appears
  that is not in it**: a new regression breaks the build, the known
  failures do not. It also reports the failures that have been fixed, so
  the baseline can be tightened.
- **`tests/ci_baseline.txt` — the known-failure baseline.** One node id
  per line, regenerated with
  `python scripts/ci_test_gate.py --write-baseline`.
- **`requirements-ci.lock` — the pinned environment for CI.**
  `requirements.txt` states the minimum versions the agent supports; the
  lock pins the versions the baseline was recorded with, so the baseline
  means the same thing on every runner. `llama-index-llms-llama-cpp` is
  deliberately absent — it pulls `llama-cpp-python`, which has no
  prebuilt wheel, and the test suite does not need it.
- **`docs/ci.md`** — how the gate works, what the known failures are, and
  how to tighten the baseline.

#### HITL question presentation

- **`components/hitl_question.py`** — the single source of truth for what a
  question is: `split_question()`, `detect_input_type()`,
  `normalise_question()` and `is_question()`. Every function is pure, so
  the whole thing is unit-testable without a workflow, an LLM or a console.
  The two copies of the detection patterns (in `hitl_agent` and
  `human_loop_handler`) and the two copies of the input-type heuristic have
  been removed — they had already drifted apart.
- **A question written as a list of choices is a menu** — "Would you like
  me to: 1. Set up sqitch? 2. Write the docs?" cannot be answered with a
  yes or a no, so the question is now typed `menu` and the operator picks
  one of the options. The input modules gained `menu_with_status()`, which
  does **not** print the options — the consumer renders them with the
  question, so they cannot appear twice. The TUI command bar shows the
  number range and takes the number; the whiptail dialog shows its own
  menu.
- **The TUI footer follows the question** — the command bar now labels the
  prompt by the kind of answer the question wants ("Answer", "Yes/No",
  "Option", "Password") instead of always saying "Answer".
- **`tests/test_hitl_question_presentation.py`** — 44 tests: the splitting,
  the input type, the normalisation, the menu, the status-aware input API
  and the wiring (the question is rendered once, the context is rendered,
  the input module never receives the question, the empty answer is a
  timeout, the answer still reaches the agent).

#### Shodan Toolkit

- **Shodan toolkit** — the agent can now query the Shodan internet-exposure
  database. Sixteen tools are exposed: `shodan_search`, `shodan_count`,
  `shodan_host`, `shodan_stats`, `shodan_trends`, `shodan_domain_info`,
  `shodan_honeyscore`, `shodan_myip`, `shodan_account_info`,
  `shodan_list_alerts`, `shodan_list_scans`, `shodan_raw`, and the four
  write-capable tools `shodan_create_alert`, `shodan_delete_alert`,
  `shodan_submit_scan` and `shodan_download`.
- **The project was moved into this repository** — the toolkit was developed
  standalone and now lives in `toolkits/shodan-toolkit/`. The move used
  `git subtree`, so the **original commits are preserved** in the history of
  the `feature/shodan-toolkit` branch, grafted under the
  `toolkits/shodan-toolkit/` prefix. The content is byte-identical to the
  upstream project (every file has the same blob hash), so the upstream
  repository stays the source of truth and `git subtree pull` can bring in
  later upstream work.
- **Reusable core package** — the library half keeps its upstream `src/`
  layout and imports **no** LlamaIndex at import time, so it stays
  independently testable and can be used as a plain library. The directory
  name contains a hyphen, so consumers import it through the alias
  `toolkits.shodan_toolkit`, which `toolkits/__init__.py` registers.
- **`agent_shodan_toolkit.py`** — the LlamaIndex adapter. It does not
  re-implement the tools: it re-uses the upstream functions verbatim and
  only rewrites the descriptions so that every tool carries the
  `Category: Security` tag the startup selection menu needs.
- **The Security category** — the Shodan tools form their own category in
  the startup tool selection menu (`--select`, and `\tools` /
  `\tool-select` in the TUI), so they can be loaded on their own.
- **`docs/shodan-toolkit.md`** — the end-user reference: installation,
  configuration, the tools, the read-only / write split, the limitations,
  the security model and the troubleshooting table.
- **`toolkits/shodan-toolkit/tests/test_agent_adapter.py`** — 19 tests for
  the adapter: the tool registration, the degradation contract, the
  error-payload convention, the raw-command guard and the load-path parity.
- **The Security category is locked down by a regression suite** —
  `tests/test_tool_selection_menu.py` now covers the Shodan tools the same
  way it covered the MikroTik ones: the category must exist, hold exactly
  the twelve read-only tools, be selectable through
  `select_tools_by_category()` and the interactive prompt, and be rendered
  in the menu. The write-capable tools must stay out of the menu unless
  `TORVALDS_SHODAN_ALLOW_MUTATING=1` is set, and the Shodan tools must be
  reachable through every load path (menu, retriever, both orchestrators).

#### Local LLM setup (Ollama)

- **`components/ollama_config.py`** - the single source of truth for the
  Ollama endpoint. `get_ollama_base_url()` resolves
  `TORVALDS_OLLAMA_HOST`, then `OLLAMA_HOST`, then
  `http://localhost:11434`, and normalises a bare `host:port` into a full
  URL with the `http://` scheme.
- **`TORVALDS_OLLAMA_HOST`** - points the agent at an Ollama server that does
  not listen on the default endpoint (another host, a container, a
  non-default port). It is used for the chat model in both orchestrators
  and for the embedding model in the tool retriever.

#### HITL: no timeout by default

- **`components/hitl_timeout.py`** — the single source of truth for the
  convention. It provides `NO_TIMEOUT` (`-1`), `normalize_timeout()` (the
  translation into the `None` that `asyncio.wait_for` and
  `Context.wait_for_event` expect), `is_no_timeout()`, `validate_timeout()`
  and `describe_timeout()` (which renders `-1` as `none` in the status
  output).

#### MikroTik RouterOS Toolkit

- **MikroTik RouterOS toolkit** — the agent can now inspect and configure
  MikroTik routers over SSH. Eight tools are exposed: list the configured
  routers, test the connection, run a single RouterOS CLI command, read a
  configuration section, export the configuration, read the device identity,
  list the interfaces, and read the health (CPU, memory, disk, recent
  errors).
- **Reusable core package** — the library half lives in
  `toolkits/MikroTik-RouterOS/` and imports **no** LlamaIndex, so it stays
  independently testable and can be used as a plain library. The directory
  name contains a hyphen, so consumers import it through the alias
  `toolkits.mikrotik_routeros`, which `toolkits/__init__.py` registers.
- **Risk-classified write path** — every command is classified before it
  runs. Reads and cosmetic changes execute directly, a configuration change
  needs `confirm=True`, and a HIGH or CRITICAL change additionally needs an
  explicit human approval through the existing console prompt. A
  `confirm=True` flag is *not* a substitute for that approval, and a
  timeout is a refusal rather than an approval.
- **Management-path escalation** — a command that would disable, remove or
  rename the interface carrying the current session is escalated to
  `CRITICAL`, because it would cut the agent off from the router mid-change.
- **Multi-line guard** — a command containing a newline, `;`, `&&`, `||`, a
  pipe or a script block is refused with `MULTILINE_UNSUPPORTED` before it
  reaches the router. MikroTik's SSH server provides no pseudo-terminal, so
  such a command cannot be delivered — and it is a common prompt-injection
  vector.
- **Two SSH transports** — a stateless `exec` channel for reads (the
  router's error text arrives cleanly separated on stderr) and a stateful
  `session` channel for changes and for verbatim captures such as
  `/export`. `mode="auto"` picks between them.
- **Structured errors** — every tool returns a dictionary with `ok=False` and
  a machine-readable code (`AUTH_FAILED`, `HOST_KEY_MISMATCH`, `UNREACHABLE`,
  `TIMEOUT`, `COMMAND_REJECTED`, `MULTILINE_UNSUPPORTED`,
  `INTERACTIVE_INPUT_REQUIRED`, `SAFE_MODE_ACTIVE`, `PAGING_DETECTED`,
  `NOT_AUTHORIZED`, `PROMPT_NOT_DETECTED`, `UNKNOWN_TARGET`). A tool never
  raises.
- **Secret redaction** — the password and the key passphrase are held as
  `SecretStr` and are scrubbed from every tool result, every log line and
  every exception message.
- **Host-key verification** — the router's host key is checked against
  `known_hosts`; a changed key is a hard stop (`HOST_KEY_MISMATCH`), never
  an automatic retry.
- **Four interactive commands** — `\routers`, `\router-health <target>`,
  `\router-interfaces <target>` and `\router-backup <target>` work in the
  classic REPL and in the multi-window TUI, and are listed by `\help` under
  **Network Devices (MikroTik RouterOS)**.
- **Target configuration** — the routers are described in
  `mikrotik_targets.yaml`, with an annotated
  `mikrotik_targets.yaml.example`. The real file is in `.gitignore`, so
  credentials never reach the repository. `MIKROTIK_TARGETS`,
  `MIKROTIK_PASSWORD` and `MIKROTIK_KEY` provide the fallbacks.
- **Graceful degradation** — `asyncssh` and `pydantic` are optional. The
  agent boots without them, and the toolkit reports that it is unavailable
  instead of breaking the boot.

#### Interactive Help Command

- **`\help` command** — typing `\help` in any interactive session now lists
  every available command together with a short description, grouped by
  category (General, Statistics, HITL, Tools, Projects, Chat). It works in the
  multi-window TUI (rendered as Markdown in the document pane) and in the
  classic linear REPL of both `agent-torvalds.py` and `agent-torvalds-mw.py`.
- **Central command registry** — the new `components/command_registry.py`
  declares every interactive command exactly once, with its description,
  usage, category, aliases and the feature flag that gates it. Both
  orchestrators render their help screen from this registry, so the help
  output can no longer drift away from the real behaviour. The help screen is
  filtered by the features that are actually enabled in the current session
  (HITL runtime toggle, Chat History Manager, Project Manager, TUI-only
  commands), so it never advertises a command that would fail.
- **TUI keyboard cheat sheet** — the TUI help screen also lists the keyboard
  navigation shortcuts (Enter, PgUp/PgDn, Up/Down, Left/Right, Home/End,
  Ctrl+C).

#### Multi-Window Agent Parity

- **Multi-Window agent feature parity** — `agent-torvalds-mw.py` now matches the
  capabilities of the classic `agent-torvalds.py` orchestrator:
  - **Startup tool selection** — new `--select` flag with an interactive category
    picker; the agent now loads only the toolkits the user chose.
  - **Project Manager** — new `--auto-scan`, `--project-type` and `--project-path`
    flags, project context injection into agent memory, and the Project Manager
    toolkits included in the full tool collection.
  - **Chat History Manager** — the multi-user, multi-session chat history is now
    initialized at startup, with the `\chat-*` runtime commands available in both
    the TUI and the classic REPL.
  - **Runtime Prompt Injection** — the system prompt is now generated dynamically
    from the active project via `PromptTemplateEngine`, with `--no-prompt-injection`,
    `--prompt-template`, `--no-tool-recommendations` and `--force-project` flags.
  - **Callback manager propagation** — the callback manager is now passed to the LLM
    at creation time so LLM-level events reach the stats and HITL handlers.
- **Full tool parity** — `--full` mode now loads every toolkit (previously only
  OS and GitHub), matching the classic orchestrator exactly.

#### Multi-Window Agent Parity

- `components/tui/tool_selection_view.py` — TUI-friendly tool discovery, category
  rendering and interactive selection.
- `components/tui/project_manager_view.py` — Markdown renderers for the project
  list, project details, git status and workspace summary.
- `components/tui/chat_history_view.py` — Markdown renderers for the chat session
  list and active session details.
#### Graceful shutdown on a signal

- **The agent stops gracefully when it is told to.**  `components/signal_handler.py`
  — the `SignalHandler` class, exported from `components/__init__.py` and wired
  into `agent-torvalds.py`.  It catches **SIGINT** (Ctrl+C), **SIGQUIT**
  (Ctrl+backslash) and **SIGTERM** (`kill <pid>`), and runs an asynchronous
  shutdown sequence when there is an event loop and a synchronous one when
  there is not.  **SIGQUIT** can dump the session state for debugging, and an
  `atexit` handler covers a normal exit.  SIGKILL cannot be caught, so
  `kill -TERM` is the way to stop the agent.

#### Readline for every console prompt

- **Every console prompt gets line editing and a history.**  The
  `components/console_input_module.py` initialises Python's `readline` once at
  import time, so every `input()` in the application gets cursor movement with
  the arrow keys, multi-line editing, and the command history — and the
  history is written to a file in the user's home directory, so it survives
  between the sessions.

#### The persistent agent cache

- **A cache for the context that is not chat.**  `agent_cache_system.py` — a
  JSON-backed cache at `~/.cache/torvalds/agent_cache.json`, configurable
  through `TORVALDS_CACHE_PATH`.  It holds the operational and technical
  context that does not belong in the conversation: the state that has to
  survive between the sessions.

#### The on-demand tool retriever

- **The tools are loaded on demand.**  `agent_tool_retriever.py` — the tools
  are indexed in a LlamaIndex `ObjectIndex` and retrieved semantically from
  the user's query, instead of every one of them being loaded into the
  context window on every turn.

### Changed

#### The deployment scripts have a home of their own

- **The generated `.env` names the variables the agent actually reads.**
  The script wrote `TORVALDS_CHAT_MODEL` and `TORVALDS_OLLAMA_BASE_URL`;
  the agent reads `TORVALDS_MODEL` and `TORVALDS_OLLAMA_HOST`, so the
  `.env` it produced configured nothing.  `TORVALDS_EMBEDDING_MODEL` is
  still written, but only for reference — the retriever hard-codes
  `nomic-embed-text`.

- **`sudo env VAR=value cmd`, never `sudo VAR=value cmd`.**  sudo only
  honours a variable set on the command line when the `setenv` option is
  set in sudoers, or when the variable survives `env_reset`.  Neither is
  guaranteed, and when the variable is refused sudo aborts the whole
  command.  `sudo env VAR=value cmd` always works, because `env` runs
  *as root*, after sudo has already reset the environment.

- **`dpkg-query` instead of `dpkg -l`.**  `dpkg -l <name>` exits **0**
  for a package that dpkg knows about but that is not installed, so it
  could not be used to test for installation.

- **The virtual environment is repaired when it is incomplete.**  When
  `ensurepip` fails, `venv` leaves a half-built tree behind — a working
  `bin/python`, but no `bin/activate` and no `pip` — and that tree was
  never repaired.  The script now recreates it.

- **A single bad requirement cannot take the deployment down.**  pip
  builds every wheel before it installs anything, so one package that
  cannot be built left the environment completely empty.  The bulk
  install now falls back to installing the requirements one by one.

- **The log file is made writable before anything is redirected to it.**
  The default is `/var/log/torvalds-deploy.log`, which only root may
  create — and every `2>>"$LOG_FILE"` in the script is a redirection,
  and a redirection that cannot be opened means the command does not
  run at all.  An ordinary user would have silently skipped every pip
  and apt call.  The log now falls back to `~/.torvalds/logs/`, and the
  script says so.

- **`--help` and `--version` are queries.**  They write to **stdout**
  now, so `--help | less` shows something, and they no longer report a
  deployment summary.  The deployment itself keeps logging to stderr.

- **The script needs no Python of its own.**  A missing or too-old
  interpreter was a fatal error, and the script died before the phase
  that installs one — on exactly the machine it exists to fix.  It is a
  warning now, and the hard check runs after the packages are in.

#### The prompt in the debug log is readable

- **The empty lines are gone from the log.**  A system prompt that
  ends with a few newlines, or a document that separates its
  paragraphs with a run of blank lines, filled the log with empty
  records.  One empty line is kept — it is a paragraph break and it
  carries meaning — and a run of them is reduced to one.  A message
  that carries nothing but whitespace reads as `(empty)`.

- **The prompt in the debug log is readable, not a repr.**  The event
  consumer used to log the whole conversation as a Python repr - one
  enormous record of escaped object syntax, spread over dozens of
  lines.  It now logs the messages the way a person reads them: the
  role, and what the message carries.

  ```console
  EventConsumer._on_agent_input: prompt: 5 messages
  EventConsumer._on_agent_input:   [0] system: You are Torvalds, a technical AI assistant that interacts with the operating system.
  EventConsumer._on_agent_input:   [1] user: I want to improve debug message for context window
  EventConsumer._on_agent_input:   [3] assistant: thinking: The user asks for a better debug message. | tool call: pwd(path=/)
  EventConsumer._on_agent_input:   [4] tool: output: ~
  ```

  A message shows its **text**, its **thinking** and the **tool calls**
  it requests.  A tool call carried in the OpenAI shape
  (`additional_kwargs["tool_calls"]`) is shown as well, so the log
  shows the same tools the model is shown.

- **The state handler holds the readable text.**  It used to hold
  `str(input)` - the repr of the whole conversation, megabytes of
  escaped object syntax for a long run.  It now holds the rendered
  messages.

#### The context guard is optional

- **The context guard is now opt-in.**  It used to be always on: every
  request was trimmed to the model's context window, and the user request
  was restored when the chat memory had trimmed it away.  The guard is
  **off by default** now, and the operator turns it on with
  `--context-guard-on` (or `TORVALDS_CONTEXT_GUARD=true`).

  The guard changes what the model is shown — it drops the oldest turns and
  shortens the ones that do not fit — so the decision belongs to the
  operator, not to the agent.

  | | Before | Now |
  |---|---|---|
  | The prompt | always trimmed to the context window | trimmed only with `--context-guard-on` |
  | `TORVALDS_CONTEXT_GUARD` | — | `true` turns the guard on, `false` (the default) leaves it off |
  | `HITLFunctionAgent.context_guard_enabled` | — | `False` (the default) |

  The guard itself did not change: `components/context_guard.py` is the same
  code, and so is the trimming in `components/hitl_agent.py`.  What changed
  is the switch around it — `take_step()` returns to the base implementation
  untouched when the guard stands down.

  **The trade-off is the price of the switch.**  With the guard off, a long
  tool-using run grows the prompt without bound; the Ollama server then
  truncates it from the front, which drops the user request, and the model
  template refuses to render a conversation without one ("No user query
  found in messages.").  The guard exists to prevent exactly that, so a
  run that reads a large file should be started with `--context-guard-on`.

#### The data analysis toolkit is a module

- **The data analysis toolkit is now a module under `toolkits/`.**  It was the
  **last** loose module at the project root, `agent_data_analysis_toolkit.py`,
  next to the other `agent_*.py` files, while every other toolkit already
  lived in a folder under `toolkits/`.  A toolkit is now one folder, like the
  MikroTik, the Shodan, the math, the Git, the GitHub, the OS, the Linux, the
  APT, the Windows, the database and the Excel one.

  | Path | Was | Now |
  |------|-----|-----|
  | `agent_data_analysis_toolkit.py` | the whole toolkit — the operations *and* the LlamaIndex adapter | split in two |
  | `toolkits/data-analysis-toolkit/operations.py` | — | the thirteen analysis operations, the **library half** |
  | `toolkits/data-analysis-toolkit/agent_data_analysis_toolkit.py` | — | the **adapter**, the only LlamaIndex-dependent module |
  | `toolkits/data-analysis-toolkit/__init__.py` | — | the public API surface |
  | `toolkits/data-analysis-toolkit/tests/` | — | the module-local tests |

  The split is the point.  The operations carry **no** LlamaIndex import, so
  they stay usable — and testable — as a plain Python library; the adapter is
  the one module that knows about the agent framework, and it is imported on
  demand.  Importing the toolkit therefore never pulls LlamaIndex into the
  process.

  The library half is built on `pandas` — the DataFrame is the data model —
  and on `numpy`, which the pivot table uses to infer the numeric columns, and
  on the standard library, and on nothing else.  The layout contract pins that
  exact set, so a new dependency cannot slip in unnoticed.

- **The import path moved.**  The package lives in a hyphenated directory, so it
  is reached through the alias that `toolkits/__init__.py` registers:

  ```python
  from toolkits.data_analysis_toolkit import read_excel_to_df  # the library
  from toolkits.data_analysis_toolkit.agent_data_analysis_toolkit import get_all_tools  # the adapter
  ```

  The **two** call sites — `agent_tool_retriever.py` and
  `agent_tool_selection.py` — were updated.  As with the other toolkits under
  `toolkits/`, the adapter is now imported **behind a guard**, so a missing or
  broken toolkit degrades to "no tools" instead of a failed boot.  The data
  analysis toolkit was **mandatory** before this change; it is optional now.

  That is not a formality.  Before this change a missing `pandas` took the
  whole agent down with an unhandled `ModuleNotFoundError`; now the agent
  boots with 142 tools instead of 155.  The behaviour of the *tools* did not
  change — the operations still report a failure as a message string and never
  raise.

- **The logger's name moved.**  It was `agent_data_analysis_toolkit`, and it is
  now `toolkits.data-analysis-toolkit.operations` — that is what
  `logging.getLogger(__name__)` does when the module moves.  The adapter
  re-exports it, so the toolkit still logs through one logger.

#### The Excel toolkit is a module

- **The Excel toolkit is now a module under `toolkits/`.**  It used to be a
  single loose module at the project root, `agent_xlsx_toolkit.py`, next to the
  other `agent_*.py` files, while the features that were already modules lived
  in folders under `toolkits/`.  A toolkit is now one folder, like the
  MikroTik, the Shodan, the math, the Git, the GitHub, the OS, the Linux, the
  APT, the Windows and the database one.

  | Path | Was | Now |
  |------|-----|-----|
  | `agent_xlsx_toolkit.py` | the whole toolkit — the operations *and* the LlamaIndex adapter | split in two |
  | `toolkits/xlsx-toolkit/operations.py` | — | the nine Excel operations, the **library half** |
  | `toolkits/xlsx-toolkit/agent_xlsx_toolkit.py` | — | the **adapter**, the only LlamaIndex-dependent module |
  | `toolkits/xlsx-toolkit/__init__.py` | — | the public API surface |
  | `toolkits/xlsx-toolkit/tests/` | — | the module-local tests |

  The split is the point.  The operations carry **no** LlamaIndex import, so
  they stay usable — and testable — as a plain Python library; the adapter is
  the one module that knows about the agent framework, and it is imported on
  demand.  Importing the toolkit therefore never pulls LlamaIndex into the
  process.

  The library half is built on `openpyxl` — the Excel file format is the file
  format, so an Excel operation is an Excel operation whether or not an agent
  framework is installed — and on the standard library, and on nothing else.
  The layout contract pins that exact set, so a new dependency cannot slip in
  unnoticed.

- **The import path moved.**  The package lives in a hyphenated directory, so it
  is reached through the alias that `toolkits/__init__.py` registers:

  ```python
  from toolkits.xlsx_toolkit import read_xlsx_file  # the library
  from toolkits.xlsx_toolkit.agent_xlsx_toolkit import get_all_tools  # the adapter
  ```

  The **two** call sites — `agent_tool_retriever.py` and
  `agent_tool_selection.py` — were updated.  As with the other toolkits under
  `toolkits/`, the adapter is now imported **behind a guard**, so a missing or
  broken toolkit degrades to "no tools" instead of a failed boot.  The Excel
  toolkit was **mandatory** before this change; it is optional now.

  That is not a formality.  Before this change a missing `openpyxl` took the
  whole agent down with an unhandled `ModuleNotFoundError`; now the agent
  boots with 146 tools instead of 155.  The behaviour of the *tools* did not
  change — the operations still report a failure as a message string and never
  raise.

- **The logger's name moved.**  It was `agent_xlsx_toolkit`, and it is now
  `toolkits.xlsx-toolkit.operations` — that is what `logging.getLogger(__name__)`
  does when the module moves.  The adapter re-exports it, so the toolkit still
  logs through one logger.

#### The database toolkit is a module

- **The database toolkit is now a module under `toolkits/`.**  It used to be a
  single loose module at the project root, `agent_db_toolkit.py`, next to the
  other `agent_*.py` files, while the features that were already modules lived
  in folders under `toolkits/`.  A toolkit is now one folder, like the
  MikroTik, the Shodan, the math, the Git, the GitHub, the OS, the Linux, the
  APT and the Windows one.

  | Path | Was | Now |
  |------|-----|-----|
  | `agent_db_toolkit.py` | the whole toolkit — the operations *and* the LlamaIndex adapter | split in two |
  | `toolkits/db-toolkit/operations.py` | — | the two SQL operations and the config loader, the **library half** |
  | `toolkits/db-toolkit/agent_db_toolkit.py` | — | the **adapter**, the only LlamaIndex-dependent module |
  | `toolkits/db-toolkit/__init__.py` | — | the public API surface |
  | `toolkits/db-toolkit/tests/` | — | the module-local tests |

  The split is the point.  The operations carry **no** LlamaIndex import, so
  they stay usable — and testable — as a plain Python library; the adapter is
  the one module that knows about the agent framework, and it is imported on
  demand.  Importing the toolkit therefore never pulls LlamaIndex into the
  process.

  Unlike the OS, the Linux and the Windows toolkit, this toolkit's library
  half is **not** dependency-free.  It needs `psycopg2` and
  `mysql-connector-python` — the two drivers — and `PyYAML`, which reads the
  configuration file.  The layout contract pins that exact set, so a new
  dependency cannot slip in unnoticed.

- **The import path moved.**  The package lives in a hyphenated directory, so it
  is reached through the alias that `toolkits/__init__.py` registers:

  ```python
  from toolkits.db_toolkit import run_postgres_query  # the library
  from toolkits.db_toolkit.agent_db_toolkit import get_all_tools  # the adapter
  ```

  The **five** call sites — `agent-torvalds.py`, `agent-torvalds-mw.py`,
  `agent_tool_retriever.py`, `agent_tool_selection.py` and
  `agent-torvalds-cpp.py` — were updated.  As with the other toolkits under
  `toolkits/`, the adapter is now imported **behind a guard**, so a missing or
  broken toolkit degrades to "no tools" instead of a failed boot.  The database
  toolkit was **mandatory** before this change; it is optional now.

  The guard is wider than `except ImportError` for this one toolkit, and it
  has to be: the toolkit reads `db_toolkit_config.yaml` **at import time**, so
  a missing or malformed configuration file raises as well.  The behaviour of
  the *tools* did not change — the operations still report a failure as a
  message string and never raise.

- **The logger's name moved.**  It was `agent_db_toolkit`, and it is now
  `toolkits.db-toolkit.operations` — that is what `logging.getLogger(__name__)`
  does when the module moves.  The adapter re-exports it, so the toolkit still
  logs through one logger.

#### The Windows toolkit is a module

- **The Windows PowerShell toolkit is now a module under `toolkits/`.**  It used to
  be a single loose module at the project root, `agent_windows_toolkit.py`, next
  to the other `agent_*.py` files, while the features that were already modules
  lived in folders under `toolkits/`.  A toolkit is now one folder, like the
  MikroTik, the Shodan, the math, the Git, the GitHub, the OS, the Linux and the
  APT one.

  | Path | Was | Now |
  |------|-----|-----|
  | `agent_windows_toolkit.py` | the whole toolkit — the operations *and* the LlamaIndex adapter | split in two |
  | `toolkits/windows-toolkit/operations.py` | — | the six PowerShell and system operations, the **library half** |
  | `toolkits/windows-toolkit/agent_windows_toolkit.py` | — | the **adapter**, the only LlamaIndex-dependent module |
  | `toolkits/windows-toolkit/__init__.py` | — | the public API surface |
  | `toolkits/windows-toolkit/tests/` | — | the module-local tests |

  The split is the point.  The operations carry **no** LlamaIndex import, so they
  stay usable — and testable — as a plain Python library; the adapter is the one
  module that knows about the agent framework, and it is imported on demand.
  Importing the toolkit therefore never pulls LlamaIndex into the process.

  Like the OS and the Linux toolkit, this toolkit's library half is built on the
  **standard library alone** — `subprocess`, `logging` and `typing`.  The one
  thing that did not move verbatim is the module header: the `os` import of the
  original was never used by any of the operations, so it was dropped rather than
  carried along.

- **The import path moved.**  The package lives in a hyphenated directory, so it is
  reached through the alias that `toolkits/__init__.py` registers:

  ```python
  from toolkits.windows_toolkit import execute_shell_command  # the library
  from toolkits.windows_toolkit.agent_windows_toolkit import get_all_tools  # the adapter
  ```

  The four call sites — `agent-torvalds.py`, `agent-torvalds-mw.py`,
  `agent_tool_retriever.py` and `agent_tool_selection.py` — were updated.  As with
  the other toolkits under `toolkits/`, the adapter is now imported **behind a
  guard**, so a missing or broken toolkit degrades to "no tools" instead of a failed
  boot.  The Windows toolkit was **mandatory** before this change; it is optional
  now.

- **The logger's name moved.**  It was `agent_windows_toolkit`, and it is now
  `toolkits.windows-toolkit.operations` — that is what `logging.getLogger(__name__)`
  does when the module moves.  The adapter re-exports it, so the toolkit still logs
  through one logger.

#### The APT toolkit is a module

- **The APT toolkit is now a module under `toolkits/`.**  It used to be a single
  loose module at the project root, `agent_apt_toolkit.py`, next to the other
  `agent_*.py` files, while the features that were already modules lived in folders
  under `toolkits/`.  A toolkit is now one folder, like the MikroTik, the Shodan,
  the math, the Git, the GitHub, the OS and the Linux one.

  | Path | Was | Now |
  |------|-----|-----|
  | `agent_apt_toolkit.py` | the whole toolkit — the operations *and* the LlamaIndex adapter *and* the command-line interface | split in three |
  | `toolkits/apt-toolkit/operations.py` | — | the thirteen package, sudo and install operations, the **library half** |
  | `toolkits/apt-toolkit/agent_apt_toolkit.py` | — | the **adapter**, the only LlamaIndex-dependent module |
  | `toolkits/apt-toolkit/cli.py` | — | the command-line interface, which used to be a `__main__` block |
  | `toolkits/apt-toolkit/__main__.py` | — | the `python -m toolkits.apt_toolkit` entry point |
  | `toolkits/apt-toolkit/__init__.py` | — | the public API surface |
  | `toolkits/apt-toolkit/tests/` | — | the module-local tests |

  The split is the point.  The operations carry **no** LlamaIndex import, so they
  stay usable — and testable — as a plain Python library; the adapter is the one
  module that knows about the agent framework, and it is imported on demand.
  Importing the toolkit therefore never pulls LlamaIndex into the process.

  Unlike the OS and the Linux toolkit, this toolkit's library half is **not**
  dependency-free.  It needs `rich` for the *console* password prompt, which is
  the default prompt method, and the repository's own
  `components.whiptail_password` for the *whiptail* one.  Both imports are
  deferred to the call and both degrade gracefully — a missing `rich` turns the
  console prompt into an error message, and a missing `components` falls back to
  the console prompt, which is the documented behaviour.

- **The import path moved.**  The package lives in a hyphenated directory, so it is
  reached through the alias that `toolkits/__init__.py` registers:

  ```python
  from toolkits.apt_toolkit import install_package          # the library
  from toolkits.apt_toolkit.agent_apt_toolkit import get_all_tools  # the adapter
  ```

  The four call sites — `agent-torvalds.py`, `agent-torvalds-mw.py`,
  `agent_tool_retriever.py` and `agent_tool_selection.py` — were updated.  As with
  the other toolkits under `toolkits/`, the adapter is now imported **behind a
  guard**, so a missing or broken toolkit degrades to "no tools" instead of a failed
  boot.  The APT toolkit was **mandatory** before this change; it is optional now.

- **The command-line interface moved.**  It used to be an
  `if __name__ == "__main__":` block at the bottom of the module; it is
  `toolkits/apt-toolkit/cli.py` now, with the package as its entry point:

  ```bash
  python -m toolkits.apt_toolkit --show-method
  python -m toolkits.apt_toolkit --prompt-method whiptail
  ```

  The options, the output and the exit codes are unchanged.  The one line that
  had to change is the example in the help text, which named the file the
  interface used to live in.

- **The logger's name moved.**  It was `agent_apt_toolkit`, and it is now
  `toolkits.apt-toolkit.operations` — that is what `logging.getLogger(__name__)`
  does when the module moves.  The adapter re-exports it, so the toolkit still logs
  through one logger.

#### The Linux toolkit is a module

- **The Linux toolkit is now a module under `toolkits/`.**  It used to be a single
  loose module at the project root, `agent_linux_toolkit.py`, next to the other
  `agent_*.py` files, while the features that were already modules lived in folders
  under `toolkits/`.  A toolkit is now one folder, like the MikroTik, the Shodan,
  the math, the Git, the GitHub and the OS one.

  | Path | Was | Now |
  |------|-----|-----|
  | `agent_linux_toolkit.py` | the whole toolkit — the shell operations *and* the LlamaIndex adapter | split in two |
  | `toolkits/linux-toolkit/operations.py` | — | the six shell and system operations, the **library half** |
  | `toolkits/linux-toolkit/agent_linux_toolkit.py` | — | the **adapter**, the only LlamaIndex-dependent module |
  | `toolkits/linux-toolkit/__init__.py` | — | the public API surface |
  | `toolkits/linux-toolkit/tests/` | — | the module-local tests |

  The split is the point.  The shell operations carry **no** LlamaIndex import, so
  they stay usable — and testable — as a plain Python library; the adapter is the
  one module that knows about the agent framework, and it is imported on demand.
  Importing the toolkit therefore never pulls LlamaIndex into the process.

  Like the OS toolkit, this toolkit's library half depends on the **standard
  library only** — `subprocess`, `os`, `logging` and `typing`.  There is no
  third-party dependency at all, so the shell operations work in any Python that
  exists.

- **The import path moved.**  The package lives in a hyphenated directory, so it is
  reached through the alias that `toolkits/__init__.py` registers:

  ```python
  from toolkits.linux_toolkit import execute_shell_command   # the library
  from toolkits.linux_toolkit.agent_linux_toolkit import get_all_tools  # the adapter
  ```

  The four call sites — `agent-torvalds.py`, `agent-torvalds-mw.py`,
  `agent_tool_retriever.py` and `agent_tool_selection.py` — were updated.  As with
  the other toolkits under `toolkits/`, the adapter is now imported **behind a
  guard**, so a missing or broken toolkit degrades to "no tools" instead of a failed
  boot.  The Linux toolkit was **mandatory** before this change; it is optional now.

- **The logger's name moved.**  It was `agent_linux_toolkit`, and it is now
  `toolkits.linux-toolkit.operations` — that is what `logging.getLogger(__name__)`
  does when the module moves.  The adapter re-exports it, so the toolkit still logs
  through one logger.

#### The OS toolkit is a module

- **The OS toolkit is now a module under `toolkits/`.**  It used to be a single
  loose module at the project root, `agent_os_toolkit.py`, next to the other
  `agent_*.py` files, while the features that were already modules lived in folders
  under `toolkits/`.  A toolkit is now one folder, like the MikroTik, the Shodan,
  the math, the Git and the GitHub one.

  | Path | Was | Now |
  |------|-----|-----|
  | `agent_os_toolkit.py` | the whole toolkit — the file-system operations *and* the LlamaIndex adapter | split in two |
  | `toolkits/os-toolkit/operations.py` | — | the file-system operations, the **library half** |
  | `toolkits/os-toolkit/agent_os_toolkit.py` | — | the **adapter**, the only LlamaIndex-dependent module |
  | `toolkits/os-toolkit/__init__.py` | — | the public API surface |
  | `toolkits/os-toolkit/tests/` | — | the module-local tests |

  The split is the point.  The file-system operations carry **no** LlamaIndex import,
  so they stay usable — and testable — as a plain Python library; the adapter is the
  one module that knows about the agent framework, and it is imported on demand.
  Importing the toolkit therefore never pulls LlamaIndex into the process.

  This toolkit is the odd one out in the series in a good way: its library half
  depends on the **standard library only** — `os`, `shutil`, `pathlib` and
  `platform`.  There is no third-party dependency at all, so the file-system
  operations work in any Python that exists.  It is the first toolkit of the series
  whose reusable half is dependency-free.

- **The import path moved.**  The package lives in a hyphenated directory, so it is
  reached through the alias that `toolkits/__init__.py` registers:

  ```python
  from toolkits.os_toolkit import pwd, ls, mkdir          # the library
  from toolkits.os_toolkit.agent_os_toolkit import get_all_tools  # the adapter
  ```

  The six call sites — `agent-torvalds.py`, `agent-torvalds-mw.py`,
  `agent_tool_retriever.py`, `agent_tool_selection.py`,
  `agent-torvalds-cpp.py` and `test_callback_events_debug.py` — were updated.  As
  with the other toolkits under `toolkits/`, the adapter is now imported **behind a
  guard**, so a missing or broken toolkit degrades to "no tools" instead of a failed
  boot.  The OS toolkit was the last toolkit that was still *mandatory*.

- **The star import keeps working.**  `agent-torvalds-cpp.py` reaches the toolkit
  with `from toolkits.os_toolkit.agent_os_toolkit import *`, and the adapter
  re-exports the eleven operations, so the file reads the same as before.

#### The GitHub toolkit is a module

- **The GitHub toolkit is now a module under `toolkits/`.**  It used to be a single
  loose module at the project root, `agent_github_toolkit.py`, next to 18 other
  `agent_*.py` files, while the features that were already modules lived in folders
  under `toolkits/`.  A toolkit is now one folder, like the MikroTik, the Shodan, the
  math and the Git one.

  | Path | Was | Now |
  |------|-----|-----|
  | `agent_github_toolkit.py` | the whole toolkit — the GitHub operations *and* the LlamaIndex adapter | split in two |
  | `toolkits/github-toolkit/operations.py` | — | the GitHub operations, the **library half** |
  | `toolkits/github-toolkit/agent_github_toolkit.py` | — | the **adapter**, the only LlamaIndex-dependent module |
  | `toolkits/github-toolkit/__init__.py` | — | the public API surface |
  | `toolkits/github-toolkit/tests/` | — | the module-local tests |

  The split is the point.  The GitHub operations carry **no** LlamaIndex import, so
  they stay usable — and testable — as a plain Python library; the adapter is the one
  module that knows about the agent framework, and it is imported on demand.
  Importing the toolkit therefore never pulls LlamaIndex into the process.

  The library half keeps exactly one third-party dependency: `requests`, the HTTP
  client the GitHub REST API is called through.  LlamaIndex is *not* on that list —
  that is the whole point of the split.

- **The import path moved.**  The package lives in a hyphenated directory, so it is
  reached through the alias that `toolkits/__init__.py` registers:

  ```python
  from toolkits.github_toolkit import github_create_pull_request   # the library
  from toolkits.github_toolkit.agent_github_toolkit import get_all_tools  # the adapter
  ```

  The four call sites — `agent-torvalds.py`, `agent-torvalds-mw.py`,
  `agent_tool_retriever.py` and `agent_tool_selection.py` — were updated.  As with
  the other toolkits under `toolkits/`, the adapter is now imported **behind a
  guard**, so a missing or broken toolkit degrades to "no tools" instead of a failed
  boot.

#### The Git toolkit is a module

- **The Git toolkit is now a module under `toolkits/`.**  It used to be a single loose
  module at the project root, `agent_git_toolkit.py`, next to 19 other `agent_*.py` files,
  while the features that were already modules lived in folders under `toolkits/`.  A toolkit
  is now one folder, like the MikroTik, the Shodan and the math one.

  | Path | Was | Now |
  |------|-----|-----|
  | `agent_git_toolkit.py` | the whole toolkit — the Git operations *and* the LlamaIndex adapter | split in two |
  | `toolkits/git-toolkit/operations.py` | — | the Git operations, the **library half** |
  | `toolkits/git-toolkit/agent_git_toolkit.py` | — | the **adapter**, the only LlamaIndex-dependent module |
  | `toolkits/git-toolkit/__init__.py` | — | the public API surface |
  | `toolkits/git-toolkit/tests/` | `tests/test_git_toolkit.py` | the module-local tests |

  The split is the point.  The Git operations carry **no** LlamaIndex import, so they stay
  usable — and testable — as a plain Python library; the adapter is the one module that
  knows about the agent framework, and it is imported on demand.  Importing the toolkit
  therefore never pulls LlamaIndex into the process.

  The library half keeps exactly one third-party dependency: `pygit2`, the binding to
  `libgit2` the toolkit is built on.  LlamaIndex is *not* on that list — that is the
  whole point of the split.

- **The import path moved.**  The package lives in a hyphenated directory, so it is reached
  through the alias that `toolkits/__init__.py` registers:

  ```python
  from toolkits.git_toolkit import git_get_status, git_commit        # the library
  from toolkits.git_toolkit.agent_git_toolkit import get_all_tools    # the adapter
  ```

  The six call sites — `agent-torvalds.py`, `agent-torvalds-mw.py`, `agent-torvalds-cpp.py`,
  `agent_tool_retriever.py`, `agent_tool_selection.py` and
  `test_callback_events_debug.py` — were updated.  As with the other toolkits under
  `toolkits/`, the adapter is now imported **behind a guard**, so a missing or broken
  toolkit degrades to "no tools" instead of a failed boot.

  The C++ orchestrator uses a star import of the adapter, so the adapter re-exports the
  27 Git functions; `from toolkits.git_toolkit.agent_git_toolkit import *` still brings in
  `git_get_latest_commit`, `git_init_repo` and the rest.

#### The math toolkit is a module

- **The math toolkit is now a module under `toolkits/`.**  It used to be a single loose
  module at the project root, `agent_math_toolkit.py`, next to 20 other `agent_*.py` files,
  while the features that were already modules lived in folders under `toolkits/`.  A toolkit
  is now one folder, like the MikroTik and the Shodan one.

  | Path | Was | Now |
  |------|-----|-----|
  | `agent_math_toolkit.py` | the whole toolkit — the mathematics *and* the LlamaIndex adapter | split in two |
  | `toolkits/math-toolkit/operations.py` | — | the mathematics, the **library half** |
  | `toolkits/math-toolkit/agent_math_toolkit.py` | — | the **adapter**, the only LlamaIndex-dependent module |
  | `toolkits/math-toolkit/__init__.py` | — | the public API surface |
  | `toolkits/math-toolkit/tests/` | `tests/test_math_toolkit.py` | the module-local tests |

  The split is the point.  The mathematics carries **no** LlamaIndex import, so it stays
  usable — and testable — as a plain Python library; the adapter is the one module that
  knows about the agent framework, and it is imported on demand.  Importing the toolkit
  therefore never pulls LlamaIndex into the process.

- **The import path moved.**  The package lives in a hyphenated directory, so it is reached
  through the alias that `toolkits/__init__.py` registers:

  ```python
  from toolkits.math_toolkit import add, multiply, evaluate_rpn            # the library
  from toolkits.math_toolkit.agent_math_toolkit import get_all_tools       # the adapter
  ```

  The six call sites — `agent-torvalds.py`, `agent-torvalds-mw.py`, `agent-torvalds-cpp.py`,
  `agent_tool_retriever.py`, `agent_tool_selection.py` and
  `test_callback_events_debug.py` — were updated.  As with the other toolkits under
  `toolkits/`, the adapter is now imported **behind a guard**, so a missing or broken
  toolkit degrades to "no tools" instead of a failed boot.

#### The legacy chat memory is gone

- **`--no-chat-history` means something different now.**  It used to select the legacy
  single-session memory.  It now means *persist nothing*: the chat history manager is not
  started and the conversation runs in an in-memory store.  The flag stays — a user-facing flag
  must not disappear — and it prints a deprecation warning.

- **`TORVALDS_TOKEN_LIMIT` now sizes the in-memory buffer.**  It was the legacy buffer's
  limit.  The manager still uses the user's own `chat_token_limit` setting; the variable is
  the limit for the in-memory fallback, and its default is still `5000`.

- **`TORVALDS_CHAT_KEY` still works, for one more release.**  The migration hook in the
  manager is unchanged: when the variable is set, the General session points at the old flat
  history so pre-existing messages stay reachable.

#### The chat history survives a database outage

- **The message bodies are still the weaker half of the degradation.**  The
  message backend falls back to an *in-memory* store, so the metadata
  survives a restart while the database is down but the messages
  themselves do not.  That is unchanged — the metadata layer was the
  half that had no fallback at all, and it is the half that had to be
  fixed before the legacy path could be removed.

#### The user can finally change their own settings

- **`token_limit` is now `chat_token_limit` — the setting says whose
  tokens it limits.**  The name said the unit but not the scope, and
  the scope is the interesting part: the codebase used `token_limit`
  for at least three other things (the model's `context_window`, the
  legacy `TORVALDS_TOKEN_LIMIT`, and the dead `TOKEN_LIMITS` constant
  in both orchestrators).  The setting governs the number of
  *chat-history* tokens the agent keeps in the memory buffer of the
  active session, and it now says so.  The rename is backwards
  compatible in three places:

  - **The database.**  `CustomDBConnector.connect()` renames the column
    in place (`ALTER TABLE users RENAME COLUMN token_limit TO
    chat_token_limit`), so an existing database keeps its values and
    needs no manual migration step.  The migration is idempotent and
    never fatal — a failure is logged as a warning, because a chat
    history that cannot be migrated is a smaller problem than a chat
    history that cannot be reached.
  - **The Python API.**  `User.token_limit` survives as a deprecated
    property (getter *and* setter), `User(token_limit=…)` still works as
    a constructor keyword, `User.to_dict()` carries both keys, and
    `User.from_dict()` accepts either.
  - **The command.**  `\chat-user set token_limit 12000` still works;
    `token_limit` is a registered alias of the canonical key, and the
    reply always names the canonical key.

  The proposal, with the alternatives that were considered and why
  they were rejected, is in
  `investigate/chat-manager-user-settings/PROPOSAL_chat_token_limit.md`.
  `TORVALDS_TOKEN_LIMIT` was **not** renamed: it configures the legacy
  compatibility buffer, whose removal is a separate phase.

#### The toolkits own their adapters

- **The Shodan toolkit dropped its `src/` level — and its nested package
  directory.** The importable package moved from
  `toolkits/shodan-toolkit/src/shodan_toolkit/` to
  `toolkits/shodan-toolkit/`: the toolkit directory *is* the package now,
  so the toolkit folder has the same shape as the MikroTik one — the
  package, the tests and the examples side by side instead of the package
  being buried one or two levels down. The import name is unchanged —
  `shodan_toolkit` for a standalone install, `toolkits.shodan_toolkit`
  through the alias — and the toolkit's own `pyproject.toml` now maps the
  package explicitly, because the directory name contains a hyphen.
- **The agent adapters now live inside their toolkit.** `agent_mikrotik_toolkit.py`
  moved from the project root to `toolkits/MikroTik-RouterOS/`, and
  `agent_shodan_toolkit.py` to
  `toolkits/shodan-toolkit/`. A toolkit is now one
  folder: the library half, the adapter that exposes it to the agent, and
  the tests — with nothing about the feature left behind at the project
  root, which carried 22 loose `agent_*.py` modules.
- **The adapters are submodules of their toolkit package**, so they are
  reached through the alias the toolkit already had:
  `from toolkits.mikrotik_routeros.agent_mikrotik_toolkit import get_all_tools`
  and `from toolkits.shodan_toolkit.agent_shodan_toolkit import get_all_tools`.
  The package directory names contain a hyphen, so this is the only spelling
  a plain `import` statement can use.
- **The adapters pull the core package in with a relative import**
  (`from . import ...`). The adapter is now part of the package it adapts,
  so it always works with the very same module objects the package exports —
  and the Shodan adapter keeps working when the toolkit is installed as a
  standalone distribution, where no `toolkits` package exists at all.
- **`import toolkits` still does not import LlamaIndex.** The adapters are
  the only LlamaIndex-dependent modules of a toolkit, so the alias shim no
  longer publishes them eagerly; they are imported on demand, by whoever
  needs them. The rule "the library half has no LlamaIndex dependency" is
  unchanged — it is now checked behaviourally as well as statically.

#### The HITL question is asked as the question it is

- **The question bank grows from 17 to 23 cases** — five of them catch the
  defect above, one of them guards the fix against being too broad (a
  relative clause must stay a yes/no question).
- **The presentation harness reports 9 invariants** instead of 8; the new
  one checks that a decorated question is asked as the open question it is.
- **New diagnostic**: `investigate/hitl-questions-issue/diag_decorated_question.py`
  — 8 mis-classifications before the fix, 0 after.

#### Shodan Toolkit

- `toolkits/__init__.py` now registers a second alias,
  `toolkits.shodan_toolkit`, next to the existing
  `toolkits.mikrotik_routeros`. Both are registered only if the package is
  importable, so `import toolkits` never fails when an optional toolkit is
  absent.
- `agent_tool_retriever.py` gained an `include_shodan_tools` flag (on by
  default), `agent_tool_selection.py` discovers the Shodan tools for the
  startup menu, and both orchestrators (`agent-torvalds.py`,
  `agent-torvalds-mw.py`) load them in the full-inventory mode.
- `docs/shodan-toolkit.md` gained a **Selecting the tools** section: what
  the Security entry in the menu looks like, how to pick it, and how the
  four write-capable tools join it after the opt-in.
- `pytest.ini` puts `toolkits/shodan-toolkit/src` on the path and adds the
  toolkit's own test suite to `testpaths`, so the 133 upstream tests run
  against the in-repository copy - the same code the adapter loads.
- **Every Shodan test now lives under `toolkits/shodan-toolkit/tests/`.**
  The adapter suite moved there from `tests/test_shodan_toolkit.py` and is
  now `tests/test_agent_adapter.py`, so the whole feature - the library and
  its agent integration - is tested from one directory. The moved file
  skips itself when the toolkit is used as a standalone library, because
  the agent-side modules it needs do not exist there.
- **`toolkits/shodan-toolkit/conftest.py`** — puts the toolkit's `src/`
  directory on `sys.path`. pytest picks the nearest configuration file when
  it is pointed at a path inside the toolkit, and `pyproject.toml` is the
  one it finds; without this the suite could only be run from the
  repository root. The upstream files themselves are untouched, so
  `git subtree pull` keeps working.

#### Local LLM setup (Ollama)

- The chat model (`agent-torvalds.py`, `agent-torvalds-mw.py`) and the
  embedding model (`agent_tool_retriever.py`) now use the resolved Ollama
  endpoint instead of the hard-coded `http://localhost:11434`. The default
  behaviour is unchanged.

#### HITL: no timeout by default

- Every HITL default is now `-1` instead of `30`: the orchestrators
  (`agent-torvalds.py`, `agent-torvalds-mw.py`), the timeout manager, the
  console and whiptail input modules, the HITL event classes, the agent
  step, the event consumer, the TUI state bridge, the MikroTik approval
  prompt and the project-manager disambiguation prompt.
- The HITL status output shows `Timeout: none` instead of `Timeout: 30s`.

#### Agent Cache Zero Stats Fix

- **Token usage extraction** — the new `components.stats_handler._extract_usage()`
  helper probes several provider response shapes (`raw["usage"]`,
  `raw["usage_metadata"]`, the raw Ollama `prompt_eval_count`/`eval_count` format,
  `additional_kwargs["usage"]` and the `usage`/`usage_metadata` attributes) instead
  of only reading `raw["usage"]`.
#### The commit history carries no Claude co-author trailer

- **The commit history carries no Claude co-author trailer.**  The Claude
  co-author attribution was found, and the history was rewritten to remove it.
  No commit in `master` names Claude as a co-author; the two
  `Co-authored-by` trailers that remain name the project's own authors.  The
  commit SHAs that the rewrite made stale were refreshed in the documentation
  that quoted them.
#### The wiki is a submodule of this repository

- **The wiki is a submodule of this repository.**  The nine wiki pages live in
  `agent-torvalds.wiki.git` and are now carried at `wiki/`, so a clone of this
  repository can bring the documentation with it: `git clone
  --recurse-submodules` fetches the pages, and a plain clone leaves the
  directory empty.  The pages are still published from the wiki repository
  itself, and the pages link to each other by their wiki names, which resolve
  on the wiki site and inside the submodule.

### Fixed

#### The deployment scripts have a home of their own

- **An unknown option exits 2, not 0.**  The script logged the error,
  printed the help and exited **0** — a deployment that was given a bad
  flag and reported success.

- **A non-interactive run can obtain sudo by itself.**  sudo keys its
  cached timestamp on the terminal, so a cache created by the calling
  shell is not visible to a script, and the script could never bootstrap
  itself.  It now establishes its own timestamp, from `SUDO_PASSWORD` or
  `SUDO_PASSWORD_FILE`.

- **`python3.-venv` is no longer requested.**  The version-specific
  venv module was added to the apt list unconditionally, and with an
  empty `PYTHON_MINOR` — which is what a machine without Python has —
  apt-get failed on the whole batch.

#### The APT toolkit is a module

- **`python -m <toolkit>` works again.**  The alias shim published *every*
  submodule of a toolkit under the toolkit's alias — including the `__main__`
  modules.  A `__main__` module is meant to be executed, not imported: publishing
  it puts it in `sys.modules`, and `runpy` then refuses to execute it.

  ```
  RuntimeWarning: 'toolkits.shodan_toolkit.__main__' found in sys.modules
  after import of package 'toolkits.shodan_toolkit', but prior to execution
  of 'toolkits.shodan_toolkit.__main__'
  ```

  The shim skips the `__main__` modules now, the way it already skipped the agent
  adapters.  This had broken the **Shodan** toolkit's `python -m
  toolkits.shodan_toolkit` long before the APT toolkit had an entry point at
  all.

- **The dead `collect_ignore` option in `pytest.ini` is gone.**  It named
  `agent_apt_toolkit.py`, and it was meant to keep pytest from collecting the
  toolkit's `test_sudo_password` operation as a test.  `collect_ignore` is **not**
  a pytest ini option — it belongs in a `conftest.py` — so pytest warned
  "Unknown config option: collect_ignore" on every run and ignored it.  The
  source module is not collected because it is not in `testpaths`, which is the
  protection every other toolkit relies on.

#### The Linux toolkit is a module

- **The split-verification check no longer depends on a branch called
  `master`.**  It asked git for the committed original by name
  (`git show master:agent_linux_toolkit.py`), and the test that drove it
  hard-coded the same name.  That works in a clone and it fails in CI: a
  CI checkout is a detached HEAD of the merge commit with a shallow
  history, so there is no `master` branch to ask, and the build went red
  with ten new failures — all of them in the check, none in the toolkit.

  The check now **finds** the original instead of assuming where it is: a
  named ref that still carries the file (`master`, `origin/master`,
  `main`, `origin/main`), and otherwise the **parent of the commit that
  deleted it** — which is exactly the state the file was in when it was
  removed.  The second step is what makes the check work in CI, and it is
  the more precise definition anyway.  The workflow now checks the
  repository out with `fetch-depth: 0`, because a shallow history cannot
  answer the question at all.

  A check that only runs where its author sits is not a check: it ran
  green on the developer's machine for the whole of the change, and the
  build found it in two minutes.

#### The Git toolkit is a module

- **The Git toolkit's own behaviour did not change.**  All 27 functions, every docstring and
  the error contract — a failure is reported as `False`, as `{"success": False, "error": ...}`
  or as an `"Error: ..."` string, never raised — moved verbatim.  The toolkit's 56 tests
  pass before and after, and the CI gate reports no new failure.

#### The user can finally change their own settings

- **A changed chat-token limit now reaches the live memory buffer.**
  The buffer caches the limit it was built with, and the cache was
  dropped only by `switch_session()` and `clear_messages()` — so a
  changed limit was inert until the operator switched sessions.  The
  settings API drops the cache itself, and a new limit is live on the
  next turn.
- **`get_memory_buffer()` no longer silently drops its override.**  The
  early return happened *before* the argument was read, so every call
  after the first one was ignored.  The buffer is now rebuilt when the
  effective limit differs from the one it was built with.

#### The toolkits own their adapters

- **A broken toolkit can no longer break the agent boot.** The adapters
  moved behind the toolkit package, so a package that fails to import
  takes the adapter with it. The two orchestrators now import them behind
  a guard and degrade to "no tools", the way the retriever and the
  `--select` menu already did.

#### A timeout the model can see

- **A timeout is no longer reported to the model as if the human had
  answered.** The operator's rule: *"-1 means stop and wait; a finite
  timeout means wait, and when it expires act on your own judgement."* The
  machinery already honoured it — the step waits forever with `-1` and
  continues when a finite timeout expires — but the model was fed the
  fallback answer as if the human had said it. With the shipped default (no
  fallback answer) it was fed an **empty turn**, which for a yes/no question
  is indistinguishable from a "no": the agent refused to act, the exact
  opposite of the rule. The model now reads *"No human response — the 1s wait
  ended without an answer. The question was not answered; act on your own
  judgement."* The fallback answer stays in the timeout log, for the audit
  trail.

#### The HITL question is asked as the question it is

- **A quoted, emphasised or labelled question is no longer prompted as a
  yes/no question.** The operator reported that a question with three choices
  was answered with `[y/N]`: the agent had written the question as
  `question: 'Which one should I use?'`, and the quotes and the label kept
  the "which" out of the head of the question — so the "should I" *inside* it
  turned the question into a confirmation. The question is now read through
  its **core** — without the quotes, the Markdown emphasis and the label —
  and the operator reads it without them too.
- **A question whose question word heads a clause is not a yes/no question.**
  "I found three options, so which one should I use?" asks for a choice: the
  "should I" sits in a subordinate clause. A wh-word in front of the offer
  now means the offer is not what the question asks. The rule stays narrow:
  a wh-word *after* the offer is a relative clause, not a question word, so
  "Should I use the tool which deletes the branch?" is still a confirmation.
- **The HITL history records the type the operator was asked for.** A menu
  question was recorded as a yes/no question, because the options were not
  passed to the type detection.

#### Git toolkit against pygit2 1.20

- **The git toolkit works again with the installed pygit2.** Every one of
  its 37 tests failed against pygit2 1.20, because the toolkit was written
  against an older API. Ten API changes were adapted:
  `Index.add()` takes one path per call (`Index.add_all()` stages
  everything); `Config.has_key()` and `Config.get()` are gone (the mapping
  interface — `key in config` and `config[key]` — replaces them);
  `Config.set_multivar()` needs a regex, so a single value is set through
  `config[key] = value`; `Repository.create_remote()` moved to
  `repo.remotes.create()`; the diff moved from the index to the repository
  (`repo.diff(target, cached=True)` compares the index with a target,
  `repo.diff()` compares the working tree with the index);
  `Diff.diffstring` is gone (the diff is iterable and yields one `Patch`
  per file, each with its own `text`); `Oid.hex` is gone (`str(oid)`);
  `Commit.short_id` is a string now, not an `Oid`; iterating the branch
  collections yields the names, not objects; `Repository.graph_ahead_behind()`
  is now `Repository.ahead_behind()`.
- **The second commit in a repository was silently refused.** The guard
  that checks whether there is anything to commit was inverted — it
  reported "no staged changes" exactly when there were staged changes, so
  `git_commit()` returned `False` for every commit after the first one in a
  repository. The guard now asks the right question.
- **`git_log_compare()` no longer reports the whole history.** The
  ahead/behind lists were supposed to stop at the shared history, but the
  filter was never applied — the exception that was meant to skip the
  shared commits was swallowed, so both branches reported every commit they
  had. The walk now stops at the first commit the other branch also
  contains.
- **`git_pull()` no longer reports success for a pull that never
  happened.** A missing remote was skipped silently and the tool answered
  "Fetch completed". It now fails with "Remote 'origin' does not exist".
- **`git_branch_rename()` works again.** pygit2 1.20 removed
  `Branches.rename()`; the reference itself is renamed now — the new one is
  created, HEAD is pointed at it, and the old one is dropped.

#### HITL question presentation

- **The question is a question, not the whole answer** — the Human-in-the-Loop
  used the **entire assistant message** as the question. A 3 180-character
  investigation report became a 3 180-character question, and the operator
  was asked to answer a report. The question is now split out of the
  message (`components/hitl_question.py`), and the report around it travels
  in the `AgentQuestionEvent.context` field, which the consumer renders
  above the question.
- **The input type follows the question, not the answer** — the type was
  guessed from the whole message with a substring match, so a report that
  merely mentioned *"secret redaction"* turned the question into a masked
  `Enter password: ` prompt and the operator never saw the question at all.
  The type is now derived from the extracted question, on word boundaries:
  a question that *asks for* a secret is a password question, a question
  that *mentions* one is not.
- **The question is rendered exactly once** — the consumer printed the
  question and then handed the same text to the input module, which printed
  it again. The consumer now owns the rendering and the input module only
  ever receives a short prompt (`[Y/n]`, `Your response: `,
  `Enter password: `, `Select option [1]: `).
- **An empty answer is a timeout, not a "no"** — pressing Enter was recorded
  as an explicit "no", so the operator could not tell the two apart. The
  input modules gained `confirm_with_status()` / `prompt_with_status()`,
  and the empty answer is now reported as `timeout=True`.
- **A rephrased question is not asked twice** — the re-ask guard compared
  the question text exactly, so "Shall I create the branch X?" followed by
  "Should I create the branch X?" asked the same thing again. The guard now
  compares the *normalised* question (case, Markdown, punctuation and the
  interrogative frame are dropped).
- **A question that ends with a code span is detected** — the question-mark
  pattern could not match `Shall I create the branch `feature/sqitch`?`, so
  the agent never asked it.
- **A question is detected once, not once per workflow replay** — the
  workflow replays the suspended step when the answer arrives, so the
  "HITL question detected" line was logged twice for one question. The
  question identity now reports whether the question is new.

#### Shodan Toolkit

- **The Security summary no longer contains a raw verb** — the menu
  describes a category with the canonical actions of its tools
  (`Actions: discover, inspect, diagnose, execute`). `shodan_myip` ("Get the
  public IP address Shodan sees for this machine") did not match any
  action pattern and fell through to the raw first word, so the summary
  read `Actions: discover, inspect, diagnose, get, execute`. The pattern
  now maps it to `inspect`, like the other lookups.
- **The Shodan tests no longer depend on the operator's environment** —
  `TORVALDS_SHODAN_ALLOW_MUTATING=1` enables the write-capable tools in
  every load path, so a developer who had it exported saw three adapter
  tests fail. The variable is now removed for the duration of the suite,
  and the tests that exercise the opt-in set it themselves.

#### HITL: no timeout by default

- **The agent no longer gives up on the user** — the Human-in-the-Loop
  timeout now defaults to **`-1`, which means "no timeout"**. The agent
  waits for the answer constantly, for as long as the human needs, instead
  of falling back to the default answer after 30 seconds. The value can be
  set to a positive number (`--hitl-timeout 60` or
  `TORVALDS_HITL_TIMEOUT=60`) to restore a deadline.
- **`-1` is no longer mangled on the way to the prompt** — the value used
  to be corrupted at four different places, each of which would have
  turned "wait forever" into a short wait:
  - `asyncio.wait_for()` treats every value `<= 0` as *expire
    immediately*, so the raw `-1` was passed straight through by the
    timeout manager and both input modules. They now translate it into
    the `None` that asyncio understands as "wait indefinitely".
  - `HumanLoopHandler` clamped the value with `max(1, default_timeout)`,
    which turned `-1` into 1 second.
  - The agent step padded the timeout with a 5 second grace period
    (`timeout=timeout + 5`), which would have turned `-1` into a 4 second
    deadline. The grace period now only applies to a *finite* timeout.
  - The TUI counted down from a negative value and displayed `0s`; it now
    shows no countdown at all.
- **`-1` is accepted as a valid timeout** by `AgentQuestionEvent` and
  `TimeoutManager` instead of being rejected as "negative". Values below
  `-1` are still rejected as typos.

#### MikroTik RouterOS Toolkit

- **The MikroTik tools were missing from the startup tool selection menu.**
  `agent_tool_selection._discover_tools()` — the single function that
  builds the `--select` menu — never imported the MikroTik adapter, so the
  eight tools (category **Network**) were absent from the menu even though
  the toolkit was fully wired into the retriever and into both
  orchestrators. The operator could not see or select the capability.
  The adapter is now imported by the discovery function, and the **Network**
  category appears in the menu of the classic REPL (`--select`) and of the
  multi-window TUI (`\tools`, `\tool-select`).
- **The menu's action summary misread the RouterOS paths.** The summary is
  built by matching the leading verb of a tool description, and the
  fallback (the lowercased first word) produced the useless labels
  `list, check, run, filter, export, get`. In addition, the RouterOS path
  `/ip/firewall/filter` in the config tool's description was matched by
  the data-analysis `filter` pattern, which reported the category as
  doing data filtering. Dedicated **Network** patterns now map the eight
  tools onto `discover, diagnose, execute, inspect, backup`.

#### Interactive Help Command

- **Classic REPL project commands** — `agent-torvalds.py` never dispatched the
  `\projects` / `\project-info` / `\project-status` / `\project-summary`
  commands, even though the multi-window agent did. The classic orchestrator
  now handles them, which keeps both agents behaviourally identical.
- **Unbound `hitl_response` in the classic REPL** — in `agent-torvalds.py` the
  variable was read outside the `if runtime_toggle_enabled:` block that
  assigns it, raising `UnboundLocalError` whenever the runtime toggle was
  disabled (`--hitl-no-runtime-toggle` or `TORVALDS_HITL_RUNTIME_TOGGLE=false`).
- **Missing HITL commands in the TUI** — the multi-window TUI only handled
  `\toggle-hitl` and `\hitl-status`. It now routes every HITL command
  (`\hitl-on`, `\hitl-off`, `\hitl-help`) through the runtime toggle.

#### Agent Cache Zero Stats Fix

- **Zero request statistics** — the persisted `request_stats` entries in the agent
  cache always recorded `llm_calls`, `total_tokens`, `prompt_tokens`,
  `completion_tokens` and `tool_call_count` as `0`, while only `duration_ms` was
  correct. Three independent root causes were fixed:
  - **Callback manager wiring** — `llama_index.core.llms.callbacks.llm_chat_callback`
    resolves the callback manager from the **LLM instance**, not from the agent.
    `FunctionAgent` is a Pydantic model with no `callback_manager` field, so
    `FunctionAgent(callback_manager=...)` and `agent.run(callback_manager=...)` are
    silently discarded and the stats handler never received a single event. The new
    `components.stats_handler.bind_callback_manager()` installs the manager on the
    LLM, where the events are actually delivered.
  - **Tool call accounting** — `CBEventType.FUNCTION_CALL` is never emitted by
    llama-index 0.14.x, so tool calls are now sourced from the workflow event
    stream. `EventConsumer` feeds them into the handler via the new
    `begin_tool_call()` / `end_tool_call()` API, keyed by `tool_id` so concurrent
    calls to the same tool stay correctly paired.
  - **Numeric normalisation** — `save_request_stats()` wrote `None` for missing
    numeric fields, which made `get_stats_summary()` raise `TypeError` during
    aggregation and degrade the summary to `{"error": ...}`. All numeric fields are
    now normalised through `agent_cache_system._as_number()`.

#### Multi-Window Agent Parity

- **TUI input reader** — keystrokes typed in a burst were truncated to the first
  character because `sys.stdin.read(1)` blocks until a full line arrives. The
  reader now consumes the raw terminal file descriptor and buffers the remainder,
  so slash commands such as `\projects` are received in full.

### Removed

#### The legacy chat memory is gone

- **`agent_chat_memory.py` is deleted.**  The module was the compatibility layer over the
  `chat_manager` package: it kept the historical `get_chat_store()` / `get_chat_memory()` /
  `chat_memory` API alive and fell back to a legacy single-key buffer when the manager was
  unavailable.  The manager is now the only source of a chat memory buffer, and the in-memory
  buffer is the last resort rather than a parallel implementation.

  The legacy path had exactly one job left — keeping the agent's memory alive when the
  database was down — and the local SQLite fallback does that job properly now, with the
  sessions intact instead of as one flat key.

  | Path | Was | Now |
  |------|-----|-----|
  | `agent_chat_memory.py` | the whole module (273 lines) | deleted |
  | `agent-torvalds.py`, `agent-torvalds-mw.py` | `import agent_chat_memory` · `agent_chat_memory.get_chat_memory()` | `from chat_manager.startup import get_memory_buffer` · `get_memory_buffer()` |
  | `agent-torvalds-cpp.py` | `agent_chat_memory.chat_memory` | `get_memory_buffer()` |
  | both orchestrators | `TOKEN_LIMITS` | deleted — it was defined and never read |

### Security

#### Shodan Toolkit

- **Read-only by default** — the four tools that change account state or
  consume credits (alerts, scans, downloads) are **not** exposed. The
  opt-in is a single environment variable, `TORVALDS_SHODAN_ALLOW_MUTATING=1`,
  which the adapter reads itself, so every load path (the retriever, the
  `--select` menu and both orchestrators) behaves identically.
- **The raw-command guard** — `shodan_raw` can run any CLI subcommand, so
  the toolkit screens the subcommand and refuses the ones that change
  state, consume credits or write files. It therefore cannot be used to
  bypass the read-only split.
- **No shell** — the `shodan` CLI is executed as an argument vector, never
  through a shell, so a query string cannot become a shell command. The API
  key is never passed on the command line either, so it cannot leak into a
  log line or an error message.

### Documentation

#### Local LLM setup (Ollama)

- **README.md - "Local LLM Setup (Ollama)"** - a step-by-step guide to
  running the agent against a local Ollama instance: installing Ollama on
  Linux, macOS, Windows and Docker, verifying the server, pulling the chat
  and embedding models, pointing the agent at the model and starting the
  agent. It also carries a hardware-sizing table and a troubleshooting
  matrix.
- **`docs/ollama-setup.md`** - the long form of the same guide, with the
  agent/Ollama architecture, the complete environment-variable reference,
  the model catalogue, a three-step verification of the whole chain
  (`/api/generate`, `/api/embeddings` and the agent's own client) and the
  housekeeping commands (`ollama ps` / `stop` / `rm`).
- The installation steps in the README now include the Ollama install and
  the two `ollama pull` commands, and Ollama moved from "optional" to
  **required** in the prerequisites - the agent has no cloud fallback.

#### MikroTik RouterOS Toolkit

- **Module README** — `toolkits/MikroTik-RouterOS/README.md` documents the
  reusable core package: the layout, the import contract (and why the hyphen
  forces the `toolkits.mikrotik_routeros` alias), the public API, the risk
  classifier and its rule order, the safety model, the two transports, the
  uniform result shape, the error taxonomy, the configuration reference, the
  library-only usage, the security notes and the limitations.
- **Root README** — the module README is linked from the new *Module
  documentation* index, from the MikroTik section and from the configuration
  section. The *Project Structure* tree now lists the `toolkits/` package,
  the `agent_mikrotik_toolkit.py` adapter and
  `mikrotik_targets.yaml.example`, all of which were missing.
#### The design proposals the work was built from

- **`docs/proposals/` holds the design documents the work was built from** —
  the agent cache system, the extended logging and statistics, the
  interactive APT package installation, the LlamaIndex memory implementation,
  the on-demand tool loading, and the pull-request tooling.
#### The documentation was audited

- **The documentation was audited.**  The root `README.md` described five of
  its toolkits twice — once in sections 1–5 and again in sections 20–24, with
  the short versions deferring to the long ones — and the duplication is gone,
  with the numbering unchanged, so no anchor moved.  A cross-reference that
  pointed at the Shodan toolkit instead of the Chat History Manager was
  corrected, the "Recent Updates" section was brought up to date, and the
  project-structure tree now names every folder and document the repository
  actually holds.  The `tools_menu_update.md` described a six-category menu
  that does not exist; it is now generated from the live twelve-category menu.

### Tests

#### Local LLM setup (Ollama)

- **`tests/test_ollama_config.py`** - 12 new tests covering the endpoint
  resolution: the default, the `TORVALDS_OLLAMA_HOST` override, the
  `OLLAMA_HOST` fallback, the precedence between the two, the
  `host:port` -> `http://host:port` normalisation, and the integration with
  the two orchestrators and the tool retriever.

#### Local LLM setup (Ollama)

- The chain was checked end to end against a live local Ollama 0.33.2
  server: the default chat model
  (`richardyoung/qwen3.6-27b-abliterated:Q4_K_M`) answers, and
  `nomic-embed-text` returns a 768-dimension embedding.
- The full test suite shows no new failures: the failure set is
  byte-identical to the baseline (77 pre-existing failures, unchanged).

#### HITL: no timeout by default

- **`tests/test_hitl_no_timeout.py`** — 28 new tests covering the helper
  module, the timeout manager, the console input module, every component
  default, the agent step (in particular that `-1` reaches
  `wait_for_event()` as `None` and not as a small number) and both
  orchestrators.

#### MikroTik RouterOS Toolkit

- `tests/test_tool_selection_menu.py` — locks the selection menu against
  the defect above: the MikroTik tools must be discoverable and must form
  the **Network** category, the category must hold nothing else, the menu
  must offer the same inventory as the retriever, and the MikroTik tools
  must be present in every load path (menu, retriever, classic
  orchestrator, multi-window orchestrator). The two pre-existing
  inventory differences are pinned explicitly, so a *new* one still fails
  the test.
- `tests/test_mikrotik_toolkit.py` — the tool layer with a mocked transport:
  the uniform result shape, the safety gate, the confirmation and approval
  policy, the multi-line guard, the error-code mapping, the redaction and
  the tool registration.
- `tests/test_mikrotik_session.py` — every error of the taxonomy mapped to
  its code, the timeout plumbing and the safe-mode and prompt-not-detected
  results.
- `tests/test_mikrotik_safety.py` — the classifier table, the injection
  patterns, the management-path escalation and the confirmation policy.
- `tests/test_mikrotik_parser.py` — the `print`, `detail`, identity and
  property parsing fixtures.
- `tests/test_mikrotik_config.py` — the tolerant YAML loader, the
  environment fallbacks, the validation and the redaction.
- `tests/test_mikrotik_integration.py` — the opt-in suite against a real
  router, skipped unless `MIKROTIK_TEST_HOST` is set.

#### Interactive Help Command

- `tests/test_help_command.py` — 32 tests covering the command registry
  (uniqueness, descriptions, alias handling, feature filtering, rendering),
  the `\help` command in the TUI and in both classic REPLs, and consistency
  between the registry and the real dispatchers (HITL toggle, chat manager,
  project view, tool selection view).

#### Agent Cache Zero Stats Fix

- `tests/test_stats_wiring.py` — 27 tests covering the callback manager binding,
  the tool-call accounting path and the numeric normalisation, using
  `MockFunctionCallingLLM` so no network access is required.
- `tests/test_stats_mock.py` — fixed the `EventPayload.TOOL_NAME` payload key,
  which does not exist in llama-index 0.14.x and made `test_token_extraction` fail.

#### Multi-Window Agent Parity

- `tests/test_multi_window_parity.py` — 56 tests covering CLI parity, tool
  collection parity, tool selection, project manager, chat history, TUI state and
  command dispatch.
- `tests/test_tui_input_reader.py` — 6 tests covering the buffered input reader.

### Investigation

#### Agent Cache Zero Stats Fix

- `investigate/agent-cache-zero-stats/` — root-cause analysis, reproduction and
  verification scripts for the zero-statistics bug.

### Notes

#### The Linux toolkit is a module

- **The behaviour did not change.**  The tool menu is identical to the one on
  `master` — the same tools, in the same order, with the same descriptions.  The
  CI gate reports the same 40 known failures, 0 new and 0 fixed.

- **`get_system_info` is defined twice.**  The Linux toolkit and the OS toolkit
  each have one, and both are loaded into the same process on Linux, so the tool
  menu carries the name twice.  That duplicate is **pre-existing** — it is on
  `master` too — and the move neither created nor changed it.  The two functions
  are different: the Linux one shells out to `uname`/`lscpu`/`free`/`df` and
  returns their output, the OS one reads `platform` directly and returns a
  dictionary of structured fields.

- **A pre-existing `SyntaxWarning` in `agent-torvalds.py`.**  Line 759 holds
  `help="Disable runtime HITL toggle commands (\toggle-hitl, \hitl-status, etc.)"`,
  and `\t` and `\h` are not valid escape sequences in a non-raw string.  The
  layout contract parses that file to check its imports, and the warning showed
  up there; the test now suppresses it.  **The bug is left alone on purpose** —
  this is a behaviour-neutral refactoring, and the fix belongs in its own change.

### Unchanged

#### The GitHub toolkit is a module

- **The behaviour.**  Every function, every docstring, the tool descriptions and the
  error contract (a failure is reported as `False` or as
  `{"success": False, "error": ...}`, never raised) were moved verbatim.  The CI gate
  reports the same 40 known failures, **0 new and 0 fixed** — and `tests/ci_baseline.txt`
  did not change at all, because the toolkit had no known failures of its own.

## 2026-09-10

- [feature] add Linux shell command toolkit and enable chat memory (2026-09-10)

## [0.1.0] - 2026-09-09

### Features

- Integrated comprehensive Git and OS toolkits into Torvald agent, enabling full interaction with Git repositories and system operations
- Added database toolkit capabilities for executing SQL queries on PostgreSQL and MySQL databases
- Enhanced mathematical toolkit with addition, multiplication, and division operations
- Implemented system operations toolkit with full OS functionality access including file management and process control

### Fixes

- Updated agent-torvalds.py with recent changes

## [0.0.1] - 2026-09-08

### Features

- Initial commit: Torvalds Functional Agent
- Initial commit

[Unreleased]: https://github.com/KostiantynBushko/agent-torvalds/compare/v1.1.0...HEAD
[1.1.0]: https://github.com/KostiantynBushko/agent-torvalds/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/KostiantynBushko/agent-torvalds/releases/tag/v1.0.0
