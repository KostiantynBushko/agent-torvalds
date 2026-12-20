# `core/web_browser` — a page the agent can read

The module that begins where `core/web_search` ends.  The search returns a
pointer — a title, a URL and the words around it — and never fetches the
page.  This module fetches it and reads it.

It is a **plain Python library**: no LlamaIndex, no agent framework, no
knowledge of the toolkit that will hold the tool.  An application with or
without an agent framework can use it.

```python
from core.web_browser import read_page, BrowserError

view = read_page("https://github.com/KostiantynBushko/agent-torvalds")

view.title        # the page's heading, as text
view.text         # Markdown: headings, lists, tables, links
view.targets      # numbered things the page may be navigated to
view.truncated    # was `text` cut by the character budget
view.warnings     # what went wrong without being fatal
```

A page that cannot be read is a typed refusal, and the message is the
reason:

```python
try:
    view = read_page(url)
except BrowserError as refusal:
    print(refusal)   # "the answer is application/pdf, not HTML"
```

## Running it in a Python shell

The examples run as they stand — from a shell started in the
**repository root**, the directory that holds `core/`, `requirements.txt`
and `agent-torvalds.py`.  Nothing has to be installed into the
interpreter: `python` puts its working directory on `sys.path`, and
`core/` is in that directory.

```bash
# from the repository root
source .venv/bin/activate      # Windows: .venv\Scripts\activate
python
```

```
>>> from core.web_browser import read_page, BrowserError
>>> view = read_page("https://github.com/KostiantynBushko/agent-torvalds")
.../.venv/.../urllib3/contrib/socks.py:50: DependencyWarning: SOCKS support in
urllib3 requires the installation of optional dependencies: specifically, PySocks.
  warnings.warn(
>>> view.title[:40]            # the real title runs to 353 characters
'GitHub - KostiantynBushko/agent-torvalds'
>>> len(view.text)             # cut at the 40 000 character budget
40000
>>> view.truncated
True
>>> len(view.targets)          # numbered from 1, per page
156
>>> view.targets[0].id, view.targets[0].label
(1, 'Skip to content')
>>> view.warnings
('the text was cut at 40000 characters; this is an excerpt of the page, not the whole of it',)
>>> exit()
```

The `DependencyWarning` arrives on **stderr**, once, before the first
result, and the page is returned anyway: read the third item below, not
the screen.  It is wrapped here.

None of that is a coincidence of the module — the example is the
project's own repository page, which is longer than the budget, so
`truncated` is `True` and `warnings` names what was cut.  A short page
answers `False` and `()`, and a smaller document gives smaller numbers.
The values above are the page's, as of this writing: a live page drifts,
and so will they.

Without activating anything, the same run is one command with the
interpreter spelled out:

```bash
.venv/bin/python -c "from core.web_browser import read_page; v = read_page('https://github.com/KostiantynBushko/agent-torvalds'); print(len(v.targets), 'targets,', len(v.text), 'characters')"
```

```
156 targets, 40000 characters
```

### Three things that go wrong at the prompt

**`SyntaxError: invalid syntax` on `view read_page(...)`.**  Python has no
`view` statement, and `>>>` is the plain CPython shell.  `view` is the
name the examples happen to give the result, so it needs the assignment:

```python
view = read_page("https://github.com/KostiantynBushko/agent-torvalds")   # correct
```

**`ModuleNotFoundError: No module named 'core'`.**  The interpreter was
started outside the repository root, so the `core/` package is not on
`sys.path`.  Either `cd` to the root first, or name the root explicitly:

```bash
PYTHONPATH=/path/to/agent-torvalds .venv/bin/python
```

**`DependencyWarning: SOCKS support in urllib3 requires ... PySocks`.**
Harmless, and it does **not** mean a proxy is configured: this module
fetches with the standard library (`http.client` and `socket`) and never
imports `urllib3`.  The parser is imported on the *first* `read_page`
call rather than at import — importing the package opens nothing — and
`trafilatura` pulls in `urllib3.contrib.socks` on its way, where urllib3
warns once that its optional SOCKS extra is absent.  The page is still
returned, and the message is printed once per interpreter, before the
first result.

## The shape

```
core/web_browser/
    __init__.py   the public surface, and the defaults
    model.py      FetchedPage, PageTarget, PageView, and the refusals
    policy.py     the egress policy: what may be fetched at all
    fetch.py      Fetcher + HttpFetcher, and the Connector behind them
    parse.py      HTML -> PageView: text, metadata, targets
    tests/        saved pages; no socket is ever opened
```

`session.py` — navigation, the visited set and the budget — is the next
step and is not here: nothing imports this package yet, and the agent's
behaviour is unchanged by it.

## The three rules that matter

**The fetch is a seam.**  `Fetcher.fetch(url) -> FetchedPage`, and a
`FetchedPage` is the *bytes* of a page and the facts about the request,
never the interpretation of them.  The interpretation is `PageView`, and
it does not know whether the bytes came off a socket or out of a rendered
DOM.  A browser backend answers the same method with the same dataclass;
the parse layer, its fixtures and its tests do not move.

**The numbering is the protocol.**  Targets are numbered from one per
page, in document order, deduplicated by canonical URL.  The model names
one by number, today to follow a link and later to act on a button.  A
new page is a new numbering; an id from the previous view is a refusal
and never a guess.

**What was cut is reported.**  `truncated` for the text,
`dropped_targets` for the links, `warnings` for everything else.  The
character budget is characters and not tokens: the module cannot know the
tokenizer behind it.

## The egress policy

An agent holding a page reader and an unrestricted socket is a pivot.  The
policy is a layer of its own — `policy.py` — and not a block inside the
HTTP client, because a browser backend needs the same rules as request
interception and would otherwise grow a second copy.

- `http` and `https` only; every other scheme is refused by name.
- loopback, private, link-local, unique-local, multicast, unspecified,
  reserved and site-local are refused **after resolution**, IPv4 and
  IPv6, including an IPv4 address written the IPv6 way.
- the address that was validated is the address connected to, and the
  certificate is still checked against the name: checking the URL string
  catches neither redirect-to-internal nor DNS rebinding.
- every redirect hop is a new hop, resolved, checked and capped.
- the body has a ceiling before and after decompression, and the
  decompression is bounded while it happens.

## What it refuses, in words

| Refusal | Raised when |
|---|---|
| `BadScheme` | not http/https |
| `PrivateAddress` | resolves to a non-public class |
| `NonHtmlContent` | the media type is not HTML, or an encoding it cannot decode |
| `TooLarge` | over a byte cap |
| `RedirectLoop` | the chain is too long or repeats |
| `HttpError` | 4xx/5xx after the retries, or no answer at all (`status == 0`) |
| `NeedsJavaScript` | an empty body, or an application shell with no text |
| `Timeout` | the clock, not the network's opinion |

`StaleTarget` and `BudgetExhausted` are named in `model.py` and raised by
the session that does not exist yet.

## What it does not do

No JavaScript rendering, no clicking, no forms, no screenshots, no
downloads, no authentication, and no evasion of bot detection.  It
identifies itself honestly and refuses rather than impersonates.  The
rendering backend is a separate PR, and it earns its own proposal:
`docs/proposals/web_browser_module.md` §13.

## The tests

```bash
python -m pytest core/web_browser/tests -q
```

175 tests, half a second, and no test opens a socket or asks a name
server: the pages are saved HTML, the resolver is a table, and the
connector answers from a dictionary.  Two rules are held from outside the
package — a fresh interpreter imports it with `socket.create_connection`
replaced by a raiser and finds no parser loaded, and a page that was
already fetched is read with the network blocked.
