# `core.web_search`

The search of the web — the question, the engines, and the answer.

The module asks one or more engines a question, and answers with a
**ranked list of pages**: a title, an absolute URL, the words around the
match, and the position.  It never fetches the page it points at and
never summarises it — a result is a pointer, and reading is the work of
the caller.

It is a **plain Python library**: no LlamaIndex import, no agent
framework, no third-party dependency.  The reference transport is the
standard library, and the providers that ship with the module need no
account and no key.  Any application can use it.

## The interface

```python
from core.web_search import search

response = search("searxng json format", limit=5)

for result in response:
    print(result.rank, result.title, result.url)

print(response.providers)          # the engines that answered
print(response.failed)             # the engines that did not
print(response.warnings)           # and why
print(response.duplicates_removed) # the pages that were already there
print(response.elapsed_ms)         # what it cost
print(response.cached)             # whether the wire was spared
```

A caller that searches more than once builds an engine of its own — the
cache of a search belongs to the engine that made it:

```python
from core.web_search import SearchQuery, default_engine

engine = default_engine()               # DuckDuckGo, Wikipedia, and
                                        # SearXNG when it is configured
engine.search("a question")
engine.search(SearchQuery(text="a question", limit=20, language="de"))
```

An engine of the caller's own:

```python
from core.web_search import DuckDuckGoProvider, WebSearchEngine

engine = WebSearchEngine([DuckDuckGoProvider()])
```

| Member | What it does |
|---|---|
| `search(text, limit=10, ...)` | one search with a fresh default engine |
| `default_engine(...)` | the engine that ships with the module |
| `WebSearchEngine(providers, ...)` | an engine over the given providers |
| `ResultCache(ttl, max_entries)` | the memory of an engine |

The providers are asked **at the same time**, so a search costs the
slowest of them and not the sum of them.

## The response

| Field | What it is |
|---|---|
| `query` | the question, with the limit the engine applied |
| `results` | the results, ranked from 1; iterating a response iterates them |
| `providers` | the engines that answered, in the order they were asked |
| `failed` | the engines that did not answer |
| `warnings` | one line per failure, naming the engine and the reason |
| `duplicates_removed` | how many results pointed at a page already in the list |
| `elapsed_ms` | how long the answer took |
| `cached` | whether the answer came out of the cache |
| `truncated` | whether results were dropped to honour the limit |
| `ok` | whether at least one engine answered |

## The rules

These are the semantics, and they are the reason the interface looks the
way it does.

1. **The order of the providers is the order of the answer.**  The
   scores of two engines measure two different things and are never
   compared — a merge that sorted by them would rank a weak result of a
   strict engine above a good result of a lenient one.  Within one
   engine, the order of the engine is kept.
2. **A score is the one the engine gave, or `None`.**  The module never
   invents a relevance.
3. **One engine failing is a search with fewer results.**  The failure
   is named in `failed` and explained in `warnings`, and the search goes
   on.  `SearchError` is raised only when **no** engine answered, so a
   response is always the answer of at least one engine, and an empty
   list of results never means two different things.
4. **An empty answer is an answer.**  Every engine answering *nothing
   matched* is a response with no results and `ok` true.
5. **A page two engines found is one result.**  The URL is canonicalised
   first, so the tracking parameters of an engine do not make one page
   into two.  Which copy survives is the one of the higher-ranked
   engine.
6. **A result carries a URL a reader can follow.**  The redirect wrapper
   of the engine is unwrapped, the relative link is resolved, the
   tracking parameters are dropped, and a `mailto:` is not a result.
7. **The text is text.**  No markup and no entity reaches a caller: what
   an engine returns as HTML is cleaned before it is reported.
8. **The cache is on by default, and it is small.**  Five minutes and
   128 questions in `default_engine`; an answer is served with
   `cached = True`.  A stale answer is dropped, not served.
9. **The logging is DEBUG, and it is never configured.**  The module adds
   no handler and sets no level; the application decides both.

## The providers

| Provider | Engine | Key | What it answers |
|---|---|---|---|
| `bing` | Bing, HTML endpoint | none | the general web, from an address DuckDuckGo refuses |
| `duckduckgo` | DuckDuckGo, HTML endpoint | none | the general web |
| `wikipedia` | MediaWiki API | none | one language of the encyclopedia |
| `searxng` | a SearXNG instance | none | the engines that instance aggregates |

The DuckDuckGo provider reads the **HTML endpoint**, not an API: there is
no contract and no version, and the day the markup changes its parser is
what changes.  That is the price of a search that works on a machine
with no account.

**A datacenter address is refused.**  Measured on 2026-12-18: the
`html` endpoint, its `lite` sibling, and both `GET` and `POST` answered
**HTTP 202** with a puzzle — *select all squares containing a duck* —
from a server address, while the API of Wikipedia answered normally from
the same machine.  The provider reports that page as a **refusal** and
never as a search that found nothing: the engine did not say the web has
no answer, it said it does not know whether the caller is a person.
From a residential address the endpoint answers results, which is where
an agent usually runs.

**The second general-web engine answers there.** Measured on 2026-12-18
from the same address: the HTML endpoint of Bing answered the same
question with ten results and **HTTP 200**, under the user agent of the
transport and with no cookie of any kind. The `bing` provider reads that
page the way the DuckDuckGo provider reads its own - no key, no contract,
one parser, one recorded fixture - and it differs from it in three
places, each one measured rather than assumed: it does not ask for a
limit (the engine ignores one: `count=5` was answered with ten blocks),
it does not state a region (`mkt=de-DE` was answered *no results* for a
question that has ten of them without it), and it needs no unwrapping of
its own markup, because the wrapper of its links is decoded by
`normalize.unwrap_redirect` like every other known wrapper.

It is **not in the default list**, and that is deliberate: a second
general-web request on every search is a cost the operator should
choose, and the choice is one variable -
`TORVALDS_WEB_SEARCH_PROVIDERS="bing,wikipedia"`.

The Wikipedia provider is the counterweight — a documented API that
answers JSON — and it is narrow on purpose: one language, one site.

## The settings

The search is configured, and the configuration is **optional**: no file
and no variable is a working installation that asks DuckDuckGo and
Wikipedia.

The file belongs to the **application**. `components/config.py` owns its
location, the precedence of the four layers — flag, environment
variable, file, default — and the provenance that `\\config` prints.
The core reads **no file**: it takes three values from anything that
answers `get` with a dotted key, which is what
`WebSearchConfig.from_config` does, and builds the engine.

    [web_search]
    providers = "duckduckgo,wikipedia"
    searxng_url = ""
    wikipedia_language = "en"

| key | default | what it does |
|---|---|---|
| `providers` | the default list | the engines, in the order their results are ranked |
| `searxng_url` | empty | the base URL of an instance; no instance is ever guessed |
| `wikipedia_language` | `en` | the language of the encyclopedia |

**The default list follows the address.** Left empty, `providers` means
DuckDuckGo then Wikipedia, and a stated `searxng_url` — in the file or
in `TORVALDS_SEARXNG_URL` — adds the instance to it. A list that *is*
written is taken exactly as it stands, and then `searxng` needs an
address. The distinction matters because the address was the only
setting this module had before the file existed, and a file must not
take it away from the operator who has one.

**A value that cannot be used is refused, not repaired**: an engine that
does not exist, an empty list, a repeated name, an address without
`http://`, a language that is not a code. `WebSearchConfigError` names
the key of the file, because a typo repaired silently is a search of a
different engine.

## The configuration

The module owns one variable, and reads it **when the engine is built**,
not when the module is imported:

| Variable | What it is |
|---|---|
| `TORVALDS_SEARXNG_URL` | the base URL of a SearXNG instance, such as `http://127.0.0.1:8080` |

Nothing else is configured.  Without the variable the SearXNG provider
is **not in the list** — an address is the operator's, and a guess would
send the questions of the agent to a machine nobody chose.

A SearXNG instance answers `format=json` only when its own settings allow
it; a default installation does not.  In `settings.yml` of the instance:

```yaml
search:
  formats:
    - html
    - json
```

A refusal is reported as the failure it is — `the answer is not JSON` —
and never as a search that found nothing.

## The failure

| Error | Where it comes from | What it means |
|---|---|---|
| `ValueError` | `SearchQuery` | an empty question, or a limit outside 1–50 |
| `ProviderError` | a provider | one engine could not answer |
| `TransportError` | the transport | the wire carried no answer |
| `SearchError` | the engine | no engine answered at all |

A provider never raises anything but `ProviderError`, and it names
itself in it.  An **untyped** failure of a provider is a defect of that
provider: the engine catches it, names the type of the error in the
warning, and keeps the search alive — a search that dies for one broken
engine has turned it into a dependency.

## Adding an engine

A provider is a shape, not a base class:

```python
from core.web_search import RawResult, SearchQuery, ProviderError


class MyEngine:
    name = "my-engine"

    def __init__(self, transport):
        self._transport = transport

    def search(self, query: SearchQuery):
        answer = self._transport.get("https://api.example.org/search",
                                     params={"q": query.text})
        if not answer.ok:
            raise ProviderError(self.name, f"HTTP {answer.status}")
        return [RawResult(title=item["title"], url=item["url"])
                for item in answer.json()]
```

Then `WebSearchEngine([DuckDuckGoProvider(), MyEngine(transport)])`, with
the new engine wherever its position in the answer belongs.

An engine that needs a key is a class of its own, and the key belongs
where the key belongs — the environment of the application, or the
configuration of the toolkit that wraps this module, never this file.

The settings check the names of the engines against `KNOWN_PROVIDERS`, and
`engine_from_config` builds them from a table of its own, so an engine that
lives elsewhere is named in **both** places — and the two are checked
against each other:

```python
settings = WebSearchConfig.from_config(
    config, known=KNOWN_PROVIDERS + ("brave",)
)
engine = engine_from_config(
    settings, builders={"brave": build_brave}
)
```

A builder is a function of the shared transport: the engine hands every
builder the same `HttpTransport` and the same `ResultCache`, so a search of
four engines is one client. A name the settings accept and no builder can
build is a `WebSearchConfigError` before the search runs, and not a
`KeyError` in the middle of one.

## The tests

```bash
python -m pytest core/web_search/tests
```

The suite opens **no connection** and waits for nothing: the transport is
a table of answers (`tests/fixtures.py::StubTransport`), a provider is a
list of results, and the time is a function the test holds.  A recorded
answer is a fixture, and a parser is proven against it.
