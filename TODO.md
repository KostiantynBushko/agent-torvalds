# TODO

Open items in this repository. Each entry records enough to act on without
re-deriving the finding.

---

## 1. Route the project-manager HITL reads through the config loader

**Status:** open — found 2026-12-21, not yet fixed
**Area:** configuration consistency (`components/config.py`, `project_manager/agent_project_manager_toolkit.py`)

### The invariant

Every setting is declared once, in the `SETTINGS` tuple in
`components/config.py` (currently 64 settings, 50 of them with an environment
variable). Every value is resolved in a single place, `Config.get()`
(`components/config.py:921`), in this fixed order, returning at the first hit:

```
command-line flag  >  environment variable  >  config file  >  default
```

For example, `TORVALDS_WEB_SEARCH_PROVIDERS` beats `providers` in
`~/.config/torvalds/config.toml`, which beats the built-in
`("duckduckgo", "wikipedia")`.

The invariant is **per setting, resolved in one place** — not a rule that each
module applies for itself. It is holding inside the registry. What is not
enforced is that every consumer actually uses the resolver.

### The problem

`project_manager/agent_project_manager_toolkit.py` reads two registered
settings straight from the environment, bypassing `Config.get()` entirely:

| Line | Code | Registered as |
|---|---|---|
| `:97` | `int(os.environ.get("TORVALDS_HITL_TIMEOUT", "-1"))` | `hitl.timeout` (`components/config.py:507`) |
| `:869` | `os.environ.get("TORVALDS_HITL_DEFAULT_ANSWER", "1")` | `hitl.default_answer` (`components/config.py:512`) |

Both settings exist in the registry, so on this code path the environment
variable and a hardcoded fallback are consulted, and **the config file never
is**.

### Two concrete consequences

1. **`hitl.timeout` set in `config.toml` is silently ignored** by the
   project-manager ambiguity prompt, while it works everywhere else. The
   operator has no way to notice this from the outside.
2. **The fallbacks disagree.** The registry default for `hitl.default_answer`
   is `''`; the direct read at `:869` falls back to `"1"`. So "nothing
   configured" means *empty answer* through `get()` and *option 1* here. This
   is exactly the drift the central registry exists to prevent — it cannot
   prevent it while a caller goes around it.

A related side effect: `\config` reports a value for `hitl.timeout` taken from
the file, while this code path uses the environment variable. The reported
configuration and the actual behaviour disagree.

### Proposed fix

- Replace both direct reads with values obtained through `Config.get()` —
  `hitl.timeout` and `hitl.default_answer`.
- Keep `-1` / `''` semantics from the registry rather than the local literals,
  so there is one default for each setting.
- The function is a toolkit entry point, so thread the loader through rather
  than constructing a `Config` inside the call if one is already in scope.
- Note: this changes live HITL behaviour (an unset `default_answer` no longer
  silently means `1`, and a file value starts taking effect). Worth a
  deliberate decision and a test, not a drive-by edit.

### Acceptance criteria

- [ ] No `os.environ` read for any key that exists in `SETTINGS` — grep for
      `os.environ` in non-test production code returns nothing for those keys.
- [ ] The ambiguity prompt honours `hitl.timeout` from `config.toml` when the
      environment variable is unset.
- [ ] The two default values agree: one definition per setting, in the registry.
- [ ] A test covers "file value set, env unset" and "env set, file set —
      env wins" for both settings.

### Secondary, lower priority: settings with no env var

14 of 64 settings have no environment variable. 12 are `hotkeys.*`, which is
reasonable — key bindings are structured values, not shell variables. The other
two look like omissions rather than decisions:

- `web_search.wikipedia_language` — its siblings `web_search.providers` and
  `web_search.searxng_url` both have one, so the provider list is overridable
  but the language is not.
- `logging.level` — `TORVALDS_LOG_FILE`, `TORVALDS_LOG_DIR`,
  `TORVALDS_LOG_MAX_SIZE` and `TORVALDS_LOG_TIMESTAMP` all exist; the most
  commonly overridden logging knob is the one without a variable.

Both are one-line additions to `SETTINGS` if wanted. Not filed as a defect —
flagging the asymmetry so it is a decision rather than an oversight.
