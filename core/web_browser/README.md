# `core/web_browser` — a page the agent can read

The module that begins where `core/web_search` ends.  The search returns a
pointer — a title, a URL and the words around it — and never fetches the
page.  This module fetches it and reads it.

It is a **plain Python library**: no LlamaIndex, no agent framework, no
knowledge of the toolkit that will hold the tool.  An application with or
without an agent framework can use it.

```python
from core.web_browser import read_page, BrowserError

view = read_page("https://example.com/article")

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

170 tests, half a second, and no test opens a socket or asks a name
server: the pages are saved HTML, the resolver is a table, and the
connector answers from a dictionary.  Two rules are held from outside the
package — a fresh interpreter imports it with `socket.create_connection`
replaced by a raiser and finds no parser loaded, and a page that was
already fetched is read with the network blocked.
