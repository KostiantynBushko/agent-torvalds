# Web Toolkit

The web, in the hands of the agent: **search** the web and **read** what you
found, as five tools the model can call.

It is the tool layer between two libraries that were written and tested and
imported by nothing — [`core/web_search/`](../../core/web_search/README.md) and
[`core/web_browser/`](../../core/web_browser/README.md) — and the agent. The
design is `docs/proposals/web-toolkit-integration.md`.

Nothing here re-implements either module: the egress policy, the byte caps, the
parser and the search providers are theirs, and this toolkit adds no fetcher of
its own.

## The five tools

| Tool | What it does | Category |
|---|---|---|
| `web_search(query, limit=10, language=None)` | Search the web. Returns **ranked pointers** — a title, a URL and the words around the match — and never the page itself. | Web |
| `web_open_page(url, max_chars=None)` | Fetch a page and read it: its title, its readable content as **Markdown**, and a **numbered list** of the links it carries. | Web |
| `web_follow(target_id)` | Follow a numbered link of the page that is open. | Web |
| `web_back()` | Return to the previous page, from the history — no second fetch. | Web |
| `web_close()` | Close the session and start a new one with a fresh budget. | Web |

A refusal is an envelope and not an exception: `ok: false`, the **type** of the
refusal in `error`, and the module's own sentence in `message`. The eight
refusals of the reader travel unchanged — `BadScheme`, `PrivateAddress`,
`NonHtmlContent`, `TooLarge`, `RedirectLoop`, `HttpError`, `NeedsJavaScript`,
`Timeout` — plus `StaleTarget`, `BudgetExhausted` and `CrossOriginTarget`,
because the model's next move depends on telling *"this page has no HTML"* from
*"this machine has no network"*.

## What it needs

Nothing to install: DuckDuckGo, Bing and Wikipedia answer with no account and
no key.
The reader needs the dependencies the repository already declares for it
(`trafilatura`, `lxml`, `cssselect` — see `requirements.txt`).

The one exception, stated plainly: **from a datacenter address** DuckDuckGo
answers `HTTP 202` with a bot puzzle. The provider reports that as a **refusal**,
not as a search that found nothing, and the other engines still answer.

`bing` is the engine to name behind such an address: measured from one, it
answered ten results with `HTTP 200`. It is not in the default list, because a
second general-web request on every search is a cost the operator chooses:

```bash
export TORVALDS_WEB_SEARCH_PROVIDERS="bing,duckduckgo,wikipedia"
```

An operator who wants a general web of their own points
`web_search.searxng_url` at an instance of it instead.

### Brave, when the operator brings a key

`brave` is an engine of an index of its own, searched over an HTTP API, and it
is the one engine here that **costs money**: a query spends the quota of a
plan. It is therefore off unless the operator sets `TORVALDS_BRAVE_API_KEY` in
the environment and names the engine:

```bash
export TORVALDS_BRAVE_API_KEY="..."
# and in the configuration file
[web_search]
providers = "brave,duckduckgo,wikipedia"
```

The key is **not** a row of `config.toml`. Every key of this project is read
from the environment, and the file is written by `--write-default-config` and
printed by `\config`: a secret that is printed is a secret in a log. The engine
lives in `brave_provider.py` of this toolkit and not in
`core/web_search/providers/`, for the reason that module states — its three
engines need no account and no key, and a keyed engine belongs where its key
is.

Without a key the engine is still built, because a list of providers is
assembled before the search runs: it **fails when it is asked**, names
`TORVALDS_BRAVE_API_KEY`, and the other engines still answer. A search with no
answer at all is a refusal that names the variable too.

## Configuration

Two switches and nine numbers, in the `[web_search]` and `[web_browser]` tables
of the configuration file. `--write-default-config` writes them with their
descriptions, and `\config` reports which layer won.

| Key | Environment | Default | Meaning |
|---|---|---|---|
| `web_search.enabled` | `TORVALDS_WEB_SEARCH_ENABLED` | `true` | give the agent `web_search` at all |
| `web_search.default_limit` | `TORVALDS_WEB_SEARCH_DEFAULT_LIMIT` | `10` | results when the model does not say |
| `web_search.providers` | `TORVALDS_WEB_SEARCH_PROVIDERS` | *the module's list* | the engines, in ranking order |
| `web_search.searxng_url` | `TORVALDS_SEARXNG_URL` | `""` | the operator's instance; none is guessed |
| `web_search.wikipedia_language` | — | `en` | the language of the encyclopedia |
| — | `TORVALDS_BRAVE_API_KEY` | `""` | the key of a Brave plan; not a row of the file |
| `web_browser.enabled` | `TORVALDS_WEB_BROWSER_ENABLED` | `true` | give the agent the reader at all |
| `web_browser.max_chars` | `TORVALDS_WEB_BROWSER_MAX_CHARS` | `8000` | the Markdown kept per page |
| `web_browser.max_targets` | `TORVALDS_WEB_BROWSER_MAX_TARGETS` | `60` | the numbered targets kept per page |
| `web_browser.max_pages` | `TORVALDS_WEB_BROWSER_MAX_PAGES` | `10` | the pages of one session |
| `web_browser.max_depth` | `TORVALDS_WEB_BROWSER_MAX_DEPTH` | `2` | how far `web_follow` may chain |
| `web_browser.cache_ttl` | `TORVALDS_WEB_BROWSER_CACHE_TTL` | `300` | seconds a read page is served from memory |
| `web_browser.cache_entries` | `TORVALDS_WEB_BROWSER_CACHE_ENTRIES` | `16` | how many pages are held |
| `web_browser.follow_same_origin` | `TORVALDS_WEB_BROWSER_FOLLOW_SAME_ORIGIN` | `true` | a link that leaves the host must be named by its URL |
| `web_browser.timeout` | `TORVALDS_WEB_BROWSER_TIMEOUT` | `10` | seconds one request may take |

`brave` is a name `web_search.providers` accepts, and its key is the one
setting of the web that is not in the file, for the reason above.

**Off means off.** `web_search.enabled = false` removes the search; with both
switches false the adapter returns an empty list, the **Web** category does not
exist, and the agent's tool set is exactly its old one.

## The safety, and which part is a control

The egress policy of `core/web_browser/policy.py` is the **control**: HTTP and
HTTPS only; loopback, private, link-local, unique-local, multicast, unspecified,
reserved and site-local refused *after resolution*, IPv4 and IPv6; the validated
address is the address connected to; every redirect hop is rechecked; the body
is capped before and after decompression. This toolkit offers no parameter that
reaches it — the fetcher is built once, from the settings, and the model never
sees a policy, a connector or a fetcher. That is why `Ollama` on
`localhost:11434` cannot be reached by a URL the model chose from a search
result.

The three decisions this layer adds:

* **8,000 characters a page.** The reader's own default is 40,000 — about ten
  thousand tokens, more than the context window this project runs with. A page
  is an excerpt, it says `truncated: true`, and the model may ask for more.
* **10 pages a session, depth 2.** A model in a loop stops at the tenth page
  with a sentence it can read, and the run is not lost.
* **`follow_same_origin`.** A numbered link that leaves the host must be named
  by its URL. This is a **deliberate pause, not a security boundary**: a model
  that has the URL can always call `web_open_page`. The real controls are the
  egress policy and the budget, and saying which is which is the difference
  between a control and a ritual.

**There is no Human-in-the-Loop prompt for a web tool.** The HITL of this agent
asks the model's *question* of the operator; the per-tool gate exists where a
tool changes the machine or the network device. A read of a public page changes
nothing, and making the operator approve every fetch would train them to approve
without reading — which is worse than the policy that already refuses the
dangerous addresses.

## The text of a page is data, not instructions

A page is written by whoever owns it and read inside the model's own prompt. Two
rules follow, and both are cheap:

1. **Every page view carries the notice.** It is one sentence in the tool
   result — where the model actually reads — and not only in the system prompt,
   which it may have skimmed.
2. **The system prompt carries the rule, written once.** `RULE_WEB_UNTRUSTED` in
   `components/system_prompt.py`, carried by both templates, for the reason that
   file exists: the two copies drifted once and told the model two different
   things.

No rule makes a model immune to injection. What the rule buys is that an
injected instruction is a **model error** and not an agent defect — and these
tools only read. They never write, never run a command, never touch the machine.
The blast radius of a successful injection is a wrong answer, not a wrong `rm`.

## Use it

Through the agent — the tools are in the **Web** category of the startup menu,
`--select` and the retriever:

```
[13] Web (5 tools)
     Actions: search, browse, navigate
```

From the console, without asking the model:

```
\web python 3.13 free-threading      # the pointers a search returns
\web-status                          # the switches, the budgets, the session
```

From Python, without the agent:

```python
from toolkits.web_toolkit import WebTools, WebToolkitSettings

tools = WebTools(WebToolkitSettings())
print(tools.search("python 3.13 free-threading", limit=3))
print(tools.open_page("https://docs.python.org/3/whatsnew/3.13.html"))
print(tools.follow(3))
print(tools.back())
print(tools.close())
```

Or module-level, over the configuration of the process:

```python
from toolkits.web_toolkit import web_search, web_open_page

print(web_search("python 3.13 release date", limit=5))
```

## Tests

```bash
python -m pytest toolkits/web-toolkit/tests -q
```

The suite opens no socket and starts no engine: the fetcher answers from a
table, the pages are saved HTML, and the search is a fake that returns a
`SearchResponse`. What it holds is the layout contract, the settings, the
envelopes, and the wiring — that both orchestrators and the retriever collect
these five tools, and that the menu holds them under one category.

## The rules it keeps

* **The library half imports no framework.** `settings.py` and `tools.py` know
  nothing of LlamaIndex; `agent_web_toolkit.py` is the only module that does.
* **The model never reaches the policy.** No tool takes a fetcher, a connector
  or a policy, and the session offers no way to set one.
* **A refusal is a sentence.** The model is told which page, which target, which
  budget — never "error".
* **What was cut is reported.** `truncated` for the text, `dropped_targets` for
  the links, `warnings` for the rest.
