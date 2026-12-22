# Web search: which engine, and where a keyed one lives

**Status:** decided and implemented in this branch — Brave, via
`toolkits/web-toolkit/brave_provider.py`.
**Date:** 2026-12-20.

## The question

`core/web_search/` ships three engines that need no account and no key:
DuckDuckGo, Wikipedia, and a SearXNG instance of the operator's own. An
operator asked for the paid engines — Brave first — and for a decision, in
writing, about *which* one and *where its key lives*.

The second half is the one with consequences. The module states the rule
itself, in `core/web_search/providers/__init__.py`:

> An engine that needs a key — Brave, Tavily, Google — is a class with the two
> members of `SearchProvider` and no more, and it belongs where its key
> belongs, not here.

and `core/web_search/README.md` says the same about the key: *the environment of
the application, or the configuration of the toolkit that wraps this module,
never this file.*

## What was measured

The claim "use the LlamaIndex web tools, they already do this" is the one that
had to be checked before any code was written. It was checked by reading the
installed wheels of the `llama-index-tools-*` family and the source tree of this
repository, with `grep -rl "tavily\|exa_py\|requests"` over the installed
distributions and over the project:

| what was looked for | what was found |
|---|---|
| a Brave tool of LlamaIndex | **none** |
| a web-search tool of LlamaIndex that works without a paid key | **none** |
| the paid web tools LlamaIndex does ship | **Tavily** and **Exa** |
| the wheels that matched "requests" | mostly transitive noise — `milvus-lite`, `litellm`, `ddtrace`, `playwright` — not web tools |
| an HTTP client the core already has | `core/web_search/transport.py`, the standard library, one `get` |

Tavily and Exa are both paid, both answer with **page text** rather than
pointers, and both were checked on PyPI for maintenance: one of the two had
released nothing for more than a year. Neither is a thing to make the search of
this project depend on.

## The options, and why the ones that lost lost

| option | verdict |
|---|---|
| **Brave** — own index, JSON API, free tier, `GET` with a key header | **chosen.** An index of its own and not a metasearch of somebody's results; the answer is a title, a URL, a description and a page age — pointers, which is what this toolkit consumes. |
| LlamaIndex `ToolSpec`s for web search | **rejected.** They would put `llama_index` into the library half of the toolkit, which the layout guard of `toolkits/web-toolkit/tests/test_package_layout.py` forbids — and the only two engines behind them need a paid key and return text. |
| Tavily / Exa | **rejected.** Paid, no free tier worth the name, and the answer is page text: it duplicates the reader, with a different truncation rule and a different egress path. |
| A local SearXNG instance as "the keyed engine" | **rejected as a substitute.** It is already supported, it needs a machine to run, and its own engines are the operator's business — an instance is a deployment, not a configuration value. |
| Scraping DuckDuckGo harder | **rejected.** `HTTP 202` and a bot puzzle from any datacenter address; the provider reports it as a refusal on purpose. |

## The decision

1. **The engine is Brave, and the provider lives in the toolkit.** The class is
   `toolkits/web-toolkit/brave_provider.py:BraveProvider` — a name and a
   `search`, and nothing else, which is the whole of `SearchProvider`. It is not
   in `core/web_search/providers/`, because the key is not there either.
2. **The key is the environment's.** `TORVALDS_BRAVE_API_KEY`, and not a row of
   `config.toml`. The file is written by `--write-default-config` and printed by
   `\config`; a secret in it is a secret in a template, in a screen and in a log.
   This is the rule the project already keeps for `ANTHROPIC_API_KEY` and
   `SHODAN_API_KEY`.
3. **The core gained a seam, not an engine.** `WebSearchConfig.from_config` takes
   `known` (the names the settings may carry) and `engine_from_config` takes
   `builders` (the engines of the caller, each a function of the shared
   transport). Both default to what the module has always done. The two are
   checked against each other, so a name that would be asked and could not be
   built fails before the search, as a `WebSearchConfigError` and not a
   `KeyError`.
4. **The engine is off unless both the key and the name are there.** The default
   list of providers is unchanged, so `pip install`-and-run still asks DuckDuckGo
   and Wikipedia and nothing that costs money.
5. **No transport change.** Brave is a `GET` with `X-Subscription-Token`, and
   `UrllibTransport.get` already carries extra headers. The `post` that Tavily or
   Exa would force is therefore **not** in this change: the transport stays one
   method until an engine that needs another one is actually chosen.

## What is deliberately not in it

* **No `post` on the transport.** One `get` is the whole interface an engine
  needs today; a second method with no caller is a guess about tomorrow.
* **No engine that returns page text.** A search here is a pointer and a page is
  a read: `max_chars`, the page budget and the egress policy belong to
  `core.web_browser`, and a search that inlines an article bypasses all three.
* **No configuration row, no template entry, no `\config` line for the key** —
  the three places a secret would be printed.
* **No retry of a refused key.** A `401` is reported and the quota is not spent
  twice; `429` is reported as the rate limit it is.

## How it is held

* `toolkits/web-toolkit/tests/test_brave_provider.py` — the answer is read, the
  key travels in the header and in no parameter, a provider without a key asks
  nobody, the count is the limit up to the ceiling of the API, and every refusal
  names what has to change.
* `tests/test_web_search_config.py` — the settings accept a name the caller
  declared and still refuse one nobody did; the caller's builder is handed the
  engine's transport; a name without a builder is refused before the search.
* `toolkits/web-toolkit/tests/test_tools.py` — a search of an engine without its
  key is a refusal that names the variable, not a crash of the run.
* `toolkits/web-toolkit/tests/test_package_layout.py` — the new module is in the
  library half, so it may not import the framework.
