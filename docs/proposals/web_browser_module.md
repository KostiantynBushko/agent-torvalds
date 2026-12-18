# Proposal: a web page the agent can read, and the browser it becomes later

**Status:** proposed — no code, no branch, no dependency, no test. This
document is the change.
**Branch:** the proposal is committed into `feature/web-search-engine`, which
it does not modify. It documents the seam that PR ends at.
**Relation to `core/web_search`:** that module finds pages and stops. Its
`SearchResult` is, in the words of its own docstring, *"a pointer: a title, a
URL and the words around it"*, and the module *"never fetches the page"*. This
document proposes the module that starts where the pointer ends. Nothing here
reopens `core/web_search`; the two meet at a URL and nowhere else.

---

## 1. The decision this document asks for

Whether the agent gets a second module — `core/web_browser` — whose contract
is **browsing**: a session that opens a page, sees it as text plus a numbered
set of things it may act on, and moves between pages by acting on those
numbers.

That contract is implemented, for now, by a static read: one HTTP request, one
parse, no JavaScript. It is implemented, later, by a real browser at the same
seam — and the point of this document is that the *later* arrives as a second
implementation, not as a second module and not as a rewrite of the first.

The part that has to be decided now, because it is expensive later, is the
interface the **model** speaks: page in, numbered targets out, action on a
target. Today a target is a link. Tomorrow a target may be a button or a text
field, and the protocol does not change.

**Naming.** The module is called `web_browser` although the first
implementation is a scraper. It is named for the contract, not the mechanism,
because the mechanism is the part that is expected to be replaced, and a
package renamed after its first implementation is a package whose import
statements every later change has to chase. The one thing the static
implementation must never do is *claim* to be a browser: it refuses a
JavaScript page by naming the reason, it does not return an empty page and let
the model imagine what was there.

---

## 2. What is true today

Established by inspection of the working copy, not by assumption:

* `SearchResult` carries `rank`, `title`, `url`, `snippet`, `provider`,
  `score`, `published_at`. No field holds page content, and none is meant to.
* No HTML-parsing library is declared in `requirements.txt` or installed in
  the virtualenv — no `bs4`, no `lxml`, no `trafilatura`. `llama-index` is a
  dependency, but its HTML node parser imports `bs4` lazily and would raise
  `ImportError` here, and `llama_index.readers.web` (`SimpleWebPageReader`,
  `BeautifulSoupWebReader`) is a **separate package that is not installed**.
* No tool in `components/` or `toolkits/` opens an arbitrary URL for its text.
  The fourteen toolkits are OS, apt, git, github, db, shodan, MikroTik, math,
  xlsx, mcp, project-rag and so on; none of them is a page reader.
* `core/web_search/normalize.py:strip_tags()` removes markup from a *snippet*.
  It has no DOM, no main-content extraction, no charset detection, no byte cap
  and no redirect handling. It is not a page reader and cannot be made one.
* `RAG/` indexes a local corpus and `RAG/tests/test_no_network.py` exists to
  keep it that way. It is not the path to a web page either.

So the agent can find a page and quote two lines of it. That is the whole of
the capability, and it is the gap this module closes.

---

## 3. Goals and non-goals

**Goals, in the order they matter.**

1. Turn a URL into text the model can use: the readable content of the page as
   Markdown, with its title and the metadata the page states about itself.
2. Expose what the page can be navigated *to*: its links, made absolute, made
   unique, put in document order, and numbered so the model can name one.
3. Give navigation a home: a session that holds a visited set, a history stack
   and a budget, so that "follow that link" is a method and not a new prompt.
4. Refuse, in words, everything this implementation cannot do — a JavaScript
   app, a PDF, a page too large, an address that points inside the machine.
5. Keep the parse layer testable with no network at all.

**Non-goals, stated so that they are reviewed and not drifted into.**

* **Not a crawler.** Following a link is a navigation the model asks for. The
  budget is a failsafe against a loop, not a breadth-first search.
* **No JavaScript execution.** A page that needs it is refused by name.
* **No evasion of bot detection.** See §13 — rendering is legitimate, looking
  human is a different project with a different risk posture.
* **No interaction.** No clicks on buttons, no form submission, no scrolling,
  no screenshots, no downloads. Those arrive with the browser backend.
* **No authentication flows.** A session is not a login.
* **Not a search engine.** Query → URLs is `core.web_search`'s job. This
  module is URL → page.

---

## 4. The shape: one package, six files

```
core/web_browser/
    __init__.py     # the public surface, and the defaults
    model.py        # FetchedPage, PageTarget, PageView — frozen dataclasses
    policy.py       # the egress policy: what may be fetched at all
    fetch.py        # Fetcher protocol + HttpFetcher — the swappable seam
    parse.py        # HTML -> PageView: text, metadata, targets
    session.py      # BrowserSession: open, follow, back, close, budget
    tests/          # fixtures of saved HTML; no socket is ever opened
```

Mirroring `core/web_search`, the same three habits:

* **the dataclasses are the contract** — frozen, documented field by field,
  the only types a caller has to know;
* **the transport is a parameter** — `HttpTransport` there, a `Fetcher` here,
  so that every test but the transport's own runs offline;
* **the module says what it could not do** — `failed`/`warnings`/`truncated`
  there, `warnings`/`truncated`/a typed refusal here.

---

## 5. The seam: the browser is an implementation of `Fetcher`

```python
class Fetcher(Protocol):
    def fetch(self, url: str) -> FetchedPage: ...
```

`FetchedPage` is the *bytes of a page and the facts about the request* — never
the interpretation of them:

```python
@dataclass(frozen=True)
class FetchedPage:
    requested_url: str              # what was asked for
    final_url: str                  # after every redirect, absolute
    status: int
    content_type: str               # media type only, lowercased
    body: bytes
    charset: Optional[str]          # from the header; the parser may disagree
    redirects: Tuple[str, ...]      # every hop, in order
    fetched_at: str                 # ISO-8601, the session's clock
```

Today `HttpFetcher` holds an HTTP client and the egress policy. Later
`BrowserFetcher` holds a page object, calls `goto()`, reads `content()` and
returns the same `FetchedPage`. **Everything above the seam is unchanged**,
because:

> `trafilatura` and `lxml` do not care who produced the HTML.

That sentence is the whole architectural argument. The parse layer, its
fixtures and its tests are the shared asset of both worlds; only the origin of
the bytes moves. It is also why the split is `fetch` / `parse` and not one
`read_page()` function — a single function is exactly what cannot be swapped
in halves.

---

## 6. The protocol the model speaks: numbered targets

Today the module returns a page as Markdown plus a list of links. Tomorrow it
must return a page as Markdown plus a list of *controls*. If the second shape
is invented later, the prompts, the tool description and the model's learned
behaviour all change with it.

So the contract is fixed here:

> A page exposes a numbered set of **actionable targets**. Each target has a
> stable id within the view, a kind, and a label. An action takes an id.

```python
@dataclass(frozen=True)
class PageTarget:
    id: int                    # 1-based, unique within the view
    kind: str                  # "link" today; "button"/"field" with a browser
    label: str                 # the text a reader would click on
    url: Optional[str]         # absolute and canonical; None if kind is not a link
    same_origin: bool          # is it the same host as the page
```

The model calls `follow(3)` both days. On the first day that means "open the
`href` of target 3"; on a later one it may mean "click it and wait". The
difference lives below the protocol, which is the only place it should live.

Two rules keep the numbering honest:

* **Ids are per view, not per session.** A view is a snapshot; a new page is a
  new numbering. A stale id is a typed refusal (§10), never a guess.
* **The order is document order**, and the count is reported even when the
  list is cut. A page with 200 links and a budget of 40 links says 160 were
  dropped, in `dropped_targets`.

---

## 7. The data the model sees

```python
@dataclass(frozen=True)
class PageView:
    url: str                       # final_url of the fetch
    title: str                     # the page's title, as text
    text: str                      # Markdown: headings, lists, tables, links
    targets: Tuple[PageTarget, ...]
    dropped_targets: int           # links cut by the target budget
    truncated: bool                # was `text` cut by the character budget
    warnings: Tuple[str, ...]      # what went wrong without being fatal
```

Three decisions in that class are worth their own paragraph.

**Markdown, not HTML and not flattened text.** Headings survive, list
structure survives, links survive, tables survive — and it costs a fraction of
the tokens of markup. trafilatura emits it directly, with `include_links`,
`include_tables` and `include_comments` flags that map one-to-one onto
settings a `read_page` tool exposes to the model. The alternative, plain text,
loses the structure an agent needs in order to *navigate* what it read; the
alternative, HTML, spends the context on `<div>`.

**Characters, not tokens.** The module cannot know the tokenizer of the model
behind it, and a module that guesses is a module that is wrong after the next
model swap. It truncates to a character budget, says `truncated: True`, and
leaves conversion to the caller that owns the tokenizer.

**`warnings`, not silence.** The heuristic that guesses "this page is a
JavaScript shell" can be wrong, and a wrong hard refusal is worse than a soft
one. So a suspected app-shell is a warning on a view that still carries what
text there was; an empty body is a typed refusal. Both are honest; neither
pretends to knowledge the parse layer does not have.

---

## 8. Navigation: the link tree, the visited set, the budget

The "link tree" this module builds is shallow on purpose: for each page, the
links it carries, deduplicated and ordered. It is not a graph of the site, and
it is not persisted — it belongs to the session that produced it.

```python
class BrowserSession:
    def open(self, url: str) -> PageView: ...
    def follow(self, target_id: int) -> PageView: ...
    def back(self) -> PageView: ...
    def close(self) -> None: ...
    @property
    def pages_read(self) -> int: ...
```

* **The visited set** is keyed on the canonical form of the URL. The
  canonicaliser already exists — `core.web_search.normalize.canonical_url()`
  strips tracking parameters and normalises the path — and it is imported, not
  copied. One canonicaliser with two callers, and the dependency runs
  `web_browser → web_search.normalize` only. `core/web_search` must never
  import `web_browser`; there is no cycle to create and none should appear.
  `absolute_url()` and `is_web_url()` are imported for the same reason.
* **The history stack** makes `back()` a pop, not a re-fetch, as long as the
  view is still cached.
* **The budget** is `pages`, `depth` and `bytes_per_session`, defaults 10, 2
  and 5 MB, refused by name when exhausted (`BudgetExhausted`). This is the
  failsafe against a model in a loop, and it is the *only* thing standing
  between this module and an accidental crawler. It is deliberately small.

The session is stateful from the first day even though today's state is three
fields. History, a visited set and a budget are exactly the state a browser
also needs; building the first version stateless is how the second version
becomes a rewrite of the caller.

---

## 9. The egress policy, and why it is a module-level concern

An agent holding `read_page` and an unrestricted socket is a pivot. This
machine runs Ollama on `localhost:11434`; a fetched URL is attacker-influenced
input in every case where the model chose it from a search result or a page.

`policy.py` answers one question — *may this URL be fetched at all* — and it
answers it for both backends:

* **Scheme allowlist:** `http` and `https`. `file:`, `gopher:`, `ftp:`, `data:`
  and `dict:` are refused by name.
* **Address classes:** after resolution, refuse loopback, private
  (RFC 1918), link-local (including `169.254.169.254`), unique-local,
  multicast, unspecified and reserved — IPv4 **and** IPv6.
* **Every redirect hop is validated again, on the resolved address.** Checking
  only the URL string catches neither of the two classic bypasses:
  redirect-to-internal, and DNS rebinding (a hostname that resolves public on
  the first lookup and private on the second). The check belongs where the
  connection is made, not where the string is parsed.
* **Caps:** redirect chain length (5), response bytes before decompression,
  decompressed bytes, target count, and a total timeout.
* **Content type:** `text/html` and `application/xhtml+xml` are parsed;
  anything else is refused with the type in the message, so that a model that
  asked for a PDF learns it asked for a PDF.

With a browser backend this same policy becomes request interception — every
subresource funnels through one place, which is *easier* to enforce than a
raw client, not harder. That is the reason the policy is a standalone layer
and not a block inside `HttpFetcher`.

---

## 10. Refusals: typed, named, and actionable

A refusal that only says "error" costs the model a turn to discover what a
typed exception says in one line. The vocabulary:

| Refusal | Raised when | The message names |
|---|---|---|
| `BadScheme` | not http/https | the scheme, and the allowed ones |
| `PrivateAddress` | resolves to a non-public class | the class and the address |
| `NonHtmlContent` | content type is not HTML | the type it got |
| `TooLarge` | over a byte cap | the cap and the size |
| `RedirectLoop` | chain too long or repeats | the chain |
| `HttpError` | 4xx/5xx after retries | the status and the final URL |
| `NeedsJavaScript` | body is empty and the page is a shell | that rendering is required, and that this implementation does not render |
| `StaleTarget` | id not in the current view | the range that is valid |
| `BudgetExhausted` | session budget spent | which budget, and its value |
| `Timeout` | the clock, not the network's opinion | the limit |

The `NeedsJavaScript` row is the important one. The honest version of that
refusal is what stops the model from explaining a page it never read.

---

## 11. Dependencies, and what they cost this repository

**Declared:** `trafilatura` (text, metadata, Markdown, internal fallback
cascade) and `lxml` + `cssselect` (structure, selectors, link extraction).
trafilatura is built on lxml, so this is **one native dependency tree**, not
two: libxml2 is the only compiled code in the picture, and wheels exist for
Linux/macOS/Windows on CPython 3.12, which is what the CI runs.

**Rejected, and why:**

| Library | Why not |
|---|---|
| `beautifulsoup4` | a convenience layer over a parser, not a parser choice; usable on top of lxml later if the ergonomics ever earn it |
| `selectolax` | fastest available, and speed is not the bottleneck: one page per query, latency owned by the network |
| `readability-lxml` | superseded; trafilatura uses it internally as a fallback, so it arrives without being chosen |
| `newspaper3k` | unmaintained |
| `playwright` | deferred to phase 2, see §13 — it is a deploy-time asset and a resource lifecycle, not a pip line |
| stdlib `html.parser` | for navigation it means writing a DOM, a selector engine and a charset sniffer. Defensible for text-only extraction; not for this |

**What it costs the CI gate.** `requirements.txt` states minimums;
`requirements-ci.lock` pins the exact versions the known-failure baseline in
`tests/ci_baseline.txt` was recorded with, so the baseline means the same
thing on every runner. A new import surface therefore moves the baseline, and
the honest sequence is: declare the dependency, re-record the lock, re-record
the baseline, **in one commit separate from the parser work** — mixed into it,
a dependency-induced failure is indistinguishable from a parsing bug. The
lock's own header already records two declared requirements deliberately
absent from it; that drift is pre-existing and this proposal neither fixes nor
worsens it.

---

## 12. The contract of testability

The rules RAG already lives by (`docs/proposals/rag-module.md` §5), restated
because they are what makes the browser swap safe:

* **T1 — Importing the package opens nothing.** No socket, no DNS, no client,
  no browser, at import. Everything heavy moves inside the call.
* **T2 — No test touches the network.** `Fetcher` is injected; the parse layer
  is fed saved HTML from `tests/fixtures/`. This module inherits the
  discipline of `RAG/tests/test_no_network.py` and `web_search`'s transport
  seam.
* **T3 — The network, the clock and the policy are parameters.**
* **T4 — Parse is tested without fetch, and fetch without parse.** Two layers,
  two test files, and a fixture that is a real page's bytes.
* **T5 — The suite runs alone**, and does not require a model, a browser or
  the agent.
* **T6 — Determinism**: no live DNS in tests; no timestamps compared.

The browser backend inherits T1–T6 with one substitution: its fetch tests run
against a local fixture server or a recorded HAR, and the browser is a test
dependency of *that* backend only.

---

## 13. What the browser changes, and what it does not

| Layer | Phase 1 (static) | Phase 2 (browser) | Survives? |
|---|---|---|---|
| `Fetcher` | HTTP + policy | `goto` + `content()` + interception | **implementation swap** |
| `parse` | trafilatura + lxml | identical | ✅ untouched |
| `session` | page, history, visited set | real context: cookies, storage, live DOM | implementation swap |
| targets | links | links, buttons, fields | ✅ protocol unchanged |
| `PageView.text` | Markdown from HTML | Markdown from rendered HTML | ✅ unchanged, and better |
| lifecycle | an object with a dict | a process that leaks if unclosed | **new** |
| CI | pure Python + wheels | `playwright install chromium`, ~400 MB image | **new** |

Three genuinely new problems arrive with phase 2, and they should be named
now so that phase 1 does not have to be rewritten for them: **process
lifecycle** (idle reaping, crash recovery, explicit close, one browser with
one context per session), **state isolation** (cookies and storage must not
leak between sessions), and **the egress policy as interception** (§9).

**On "it should not be different from a normal user's browser."** That
sentence contains two different goals with two different costs:

* *Rendering JavaScript so the content exists at all* — legitimate, necessary,
  and where nearly all the value is. This is Playwright doing its job.
* *Not being identifiable as automation* — a separate project: stock headless
  Chromium is trivially distinguishable at the network layer (TLS/JA3
  fingerprint) and in JavaScript (`navigator.webdriver`, headless user agent,
  CDP artefacts). Closing that gap means patched browsers and fingerprint
  spoofing, and it collides with `robots.txt` and site terms in a way that
  rendering does not.

The module stays on the near side of that line: it honours `robots.txt`
(`urllib.robotparser`, stdlib, ~ten lines), it identifies itself honestly, and
it refuses rather than impersonates. Anti-detection, if it is ever wanted, is
its own proposal, argued on its own merits.

---

## 14. Risks

1. **SSRF — the highest.** Mitigated by §9, and specifically by revalidating
   the *resolved* address on every hop. A policy that reads the URL string is
   a policy that is bypassed by the third redirect.
2. **The numbered protocol bakes in "link".** Today's `kind` is a string, not
   a link-only type, and `follow()` is documented as *act on target N* from
   the start; that is the mitigation, and it is why §6 exists before §7.
3. **An accidental crawler.** `follow()` plus a budget is one refactor away
   from a queue. The budget is per session, the default is ten pages, and the
   session is owned by the caller that opened it.
4. **Parser drift.** Sites change; extraction quality moves silently. Fixtures
   are recorded pages, and a fixture that stops extracting is a failing test,
   not a mystery in production.
5. **Context cost.** A 50 KB article is several thousand tokens of Markdown.
   `truncated` and the character budget are the control; the model must be
   told when it is reading an excerpt.
6. **A dependency the project does not need yet.** Real: `lxml` is native
   code that has to be installed everywhere the agent runs. Accepted because
   the alternative is a hand-written parser that will be replaced by lxml
   anyway, one release later.

---

## 15. Open questions — deliberately not decided here

1. Is `read_page` exposed to the model inside the **web_search toolkit** or as
   a **toolkit of its own**? (Leaning: its own — it has a session and a
   lifecycle, which a stateless search does not.)
2. Do links **off the current host** get followed by default, or does
   `same_origin` gate `follow()`? The field is in `PageTarget` either way.
3. **Cache**: reuse the TTL pattern of `core/web_search/cache.py`
   (`ResultCache.get/put`), or a page cache of its own? Pages are heavier than
   results and deserve their own TTL.
4. Default budgets: pages, depth, characters per view, bytes per response —
   the numbers in §8 are proposed, not measured.
5. Does phase 1 expose **headings and tables** as structured fields, or only
   inside the Markdown? (Leaning: Markdown only; structure as a field is what
   the accessibility tree gives for free in phase 2.)
6. `robots.txt` in phase 1 or phase 2? (§13 leans phase 1 — it is cheap and
   it is the difference between a reader and a scraper.)

---

## 16. Phasing

* **PR A — this document.** No code.
* **PR B — the package, dark.** `model`, `policy`, `fetch`, `parse`, and their
  offline tests. No session, no tool, nothing imports it, nothing in the
  agent's behaviour changes. This is the reviewable half: the dataclasses, the
  refusal vocabulary, the extraction quality on recorded pages.
* **PR C — the session and the tool.** `session.py`, navigation, budgets, the
  cache, and the wiring that puts the tool in front of the model with its
  description. The first PR after which the agent's answers can quote a page.
* **PR D — the browser backend.** Deferred until PR C has real usage numbers:
  how often `NeedsJavaScript` is raised in practice is the only honest
  argument for paying for Chromium. It is a `Fetcher` implementation plus a
  lifecycle, and it earns its own proposal when it is proposed.

---

## 17. What phase 1 being finished looks like

Observable, and not "the module exists":

1. Given a URL, the module returns Markdown, a title, and a numbered target
   list; given a second URL, it returns a different page, and the numbering
   starts again at 1.
2. `follow(3)` on a view returns the page that is the `href` of target 3.
3. A JavaScript-only page is refused with `NeedsJavaScript` — the model is
   told it could not read the page, not shown an empty one.
4. `http://localhost:11434` and `http://169.254.169.254` are refused as
   `PrivateAddress`, and so is a redirect from a public host to either.
5. `pytest core/web_browser` passes with the network unplugged, and importing
   the package opens nothing (T1, T2).
6. The agent answers a question **from the body of a page** whose snippet did
   not contain the answer, and the answer quotes the page. That is the whole
   point, and it is the last check, not the first.
