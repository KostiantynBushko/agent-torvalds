# Gmail MCP — setup and configuration

A step-by-step guide to wiring the **Gmail remote MCP server** into the
agent, so the agent can search the mailbox, read threads, write drafts and
send mail.

The server is reached through a **bridge**, `mcp-remote`, because the MCP
client of the agent speaks the protocol but carries no OAuth flow. This
document is the recipe that produces a working installation, written so it
can be repeated on another machine or rebuilt from scratch.

The module reference for the client itself — the transports, the config
format, the way the tools are materialized — is
[`toolkits/mcp-toolkit/README.md`](../toolkits/mcp-toolkit/README.md). This
page is the *end-user* reference for one particular server.

---

## Table of Contents

1. [What this is](#1-what-this-is)
2. [How it fits together](#2-how-it-fits-together)
3. [Prerequisites](#3-prerequisites)
4. [The Google Cloud project and the OAuth client](#4-the-google-cloud-project-and-the-oauth-client)
5. [The OAuth client file](#5-the-oauth-client-file)
6. [The server block in `mcp.toml`](#6-the-server-block-in-mcptoml)
7. [The first sign-in](#7-the-first-sign-in)
8. [Verify](#8-verify)
9. [Use it from the agent](#9-use-it-from-the-agent)
10. [The tools](#10-the-tools)
11. [The scopes](#11-the-scopes)
12. [Troubleshooting](#12-troubleshooting)
13. [Security](#13-security)
14. [Reference](#14-reference)

---

## 1. What this is

Google publishes a **remote MCP server** for Gmail at

```
https://gmailmcp.googleapis.com/mcp/v1
```

It speaks the Model Context Protocol over Streamable HTTP and authenticates
with OAuth 2.0 against Google.

The agent's MCP client speaks the protocol over HTTP but carries **no OAuth
flow and no bearer token** — it is a plain protocol client. So the server is
reached through a **bridge**: `mcp-remote`, a small Node program that speaks
the protocol over **stdio** on this side and over **Streamable HTTP** on the
other, and that owns the sign-in.

```
  agent-torvalds
       │  MCP over stdio (newline-delimited JSON)
       ▼
  mcp-remote  ── owns the OAuth token, refreshes it, never shows it ──
       │  MCP over Streamable HTTP + Bearer token
       ▼
  https://gmailmcp.googleapis.com/mcp/v1
       │
       ▼
  Gmail
```

The consequence that matters: **the agent never sees a credential.** The
bridge keeps the token in `~/.mcp-auth` and refreshes it on its own. The
agent asks for a tool, the tool call goes out, the mail comes back.

---

## 2. How it fits together

Three pieces, and each one lives in a different place:

| Piece | Where it lives | What it is |
|---|---|---|
| the **OAuth client** | `~/.config/torvalds/oauth_client_info.json` | the `client_id` and the `client_secret` of the Google Cloud project |
| the **server block** | `~/.config/torvalds/mcp.toml` | the `[[servers]]` entry that names the bridge, the URL, the scopes and the description |
| the **token** | `~/.mcp-auth/mcp-remote-v1/` | written by the bridge at the first sign-in, refreshed by it afterwards |

The agent reads only the middle one. The first is read by the bridge, and the
third is written and read by the bridge alone.

The MCP toolkit itself is part of the agent repository and needs no
configuration of its own — see
[`toolkits/mcp-toolkit/README.md`](../toolkits/mcp-toolkit/README.md) for the
module reference.

> **On the path of the client file.** This guide puts it in
> `~/.config/torvalds/`, next to the configuration it belongs to. The path is
> arbitrary — the existing installation on the development machine keeps it in
> `~/NOTES/GMail-MCP/` — but it must be **absolute** in `mcp.toml`, because the
> bridge does not expand `~`. See [§ 6.3](#63-the-path-must-be-absolute).

---

## 3. Prerequisites

| | |
|---|---|
| **Node.js 18 or newer** | `mcp-remote` runs under `npx`. Check with `node --version` |
| **npx** | ships with Node. Check with `npx --version` |
| **A Google account** | the account whose mailbox the agent will reach |
| **The agent repository** | with its virtual environment set up — see the [README](../README.md) |
| **A browser on this machine** | the first sign-in opens one. A headless machine needs the device-code flow instead — see [§ 12](#12-troubleshooting) |

> **A note on the Node and npm versions.** A recent `npm` refuses to run on a
> Node older than the one it was built for, and says so:
>
> ```
> npm warn cli npm v12.2.3 does not support Node.js v22.22.1.
> This version of npm supports the following node versions:
> `^22.22.2 || ^24.15.0 || >=26.0.0`.
> ```
>
> It is a **warning, not a failure** — `npx` still resolves and runs the
> bridge. It is worth knowing about because it is the first thing printed when
> the bridge is started by hand, and it looks like the failure when a real one
> follows it.

---

## 4. The Google Cloud project and the OAuth client

The Gmail MCP server does not use dynamic client registration. It needs a
**pre-registered OAuth client**, which means a Google Cloud project.

### 4.1 Create the project

1. Open <https://console.cloud.google.com/>.
2. Pick or create a project — the project picker is at the top of the page.
3. Open **APIs & Services → Library**.

### 4.2 Enable the Gmail API

1. In the library, search for **Gmail API**.
2. Open it and press **Enable**.

### 4.3 Configure the consent screen

1. **APIs & Services → OAuth consent screen**.
2. Choose **External** (unless the project belongs to a Workspace
   organisation, in which case **Internal** is the right choice and the
   consent screen is skipped entirely).
3. Fill in the application name and the support e-mail.
4. Under **Test users**, press **+ ADD USERS** and add the Google account
   whose mailbox the agent will reach.

> While the consent screen is in **Testing** mode, only the accounts listed
> as test users can grant access. That is enough for a single-operator
> setup, and it is the mode the development machine uses.

### 4.4 Create the OAuth client

1. **APIs & Services → Credentials**.
2. Press **+ CREATE CREDENTIALS → OAuth client ID**.
3. Application type: **Desktop app**.
4. Name it — `agent-torvalds gmail` is a good name.
5. Press **Create**.

> **Why "Desktop app" and not "Web application".**
> The bridge derives its OAuth callback port from the configuration, so the
> port is not known in advance and can change when the configuration
> changes. A **Desktop app** client is a native client: Google accepts a
> loopback redirect URI (`http://localhost:<any port>/oauth/callback`)
> without the port being registered, so the derived port always works.
>
> A **Web application** client requires the exact redirect URI to be
> registered, port included. If you use that type, run the sign-in once
> ([§ 7](#7-the-first-sign-in)), read the `redirect_uri` out of the URL the
> bridge prints, and add it to the client's authorised redirect URIs — then
> repeat the sign-in.

### 4.5 Download the client

Press **Download JSON** on the new credential. The file is named
`client_secret_<project-number>.apps.googleusercontent.com.json`.

---

## 5. The OAuth client file

The bridge reads the client from a JSON file of its own, with the two fields
it needs, **at the top level**:

```json
{
  "client_id": "<project-number>.apps.googleusercontent.com",
  "client_secret": "<the client secret>"
}
```

The file downloaded in [§ 4.5](#45-download-the-client) does **not** have
that shape. Google nests the fields under an `installed` key, and carries
four more that the bridge does not want:

```json
{
  "installed": {
    "client_id": "...",
    "project_id": "...",
    "auth_uri": "...",
    "token_uri": "...",
    "auth_provider_x509_cert_url": "...",
    "client_secret": "...",
    "redirect_uris": ["http://localhost"]
  }
}
```

So the two fields have to be lifted out of it. With `jq`:

```bash
mkdir -p ~/.config/torvalds
jq '.installed | {client_id, client_secret}' \
  ~/Downloads/client_secret_<project-number>.apps.googleusercontent.com.json \
  > ~/.config/torvalds/oauth_client_info.json
chmod 600 ~/.config/torvalds/oauth_client_info.json
```

Without `jq`, the same two fields by hand:

```bash
cat > ~/.config/torvalds/oauth_client_info.json <<'EOF'
{
  "client_id": "<project-number>.apps.googleusercontent.com",
  "client_secret": "<the client secret>"
}
EOF
chmod 600 ~/.config/torvalds/oauth_client_info.json
```

Check the result before going on — it must be the two fields, at the top
level:

```bash
cat ~/.config/torvalds/oauth_client_info.json
```

The `chmod` matters: the file carries a **client secret**. See
[§ 13](#13-security).

---

## 6. The server block in `mcp.toml`

The MCP servers of the agent live in a file of their own, next to the
configuration of the agent:

```
~/.config/torvalds/mcp.toml
```

The file is **optional** — without it the agent has no MCP tools and runs as
it does today. The absence of the file *is* the "off" state.

Add this block:

```toml
[[servers]]
name = "gmail"
transport = "stdio"
command = "npx"
args = [
  "-y",
  "mcp-remote",
  "https://gmailmcp.googleapis.com/mcp/v1",
  # The OAuth client of the operator.  The file is read by the bridge,
  # so the secret stays out of the process list, and the file itself is
  # readable by the operator alone.
  "--static-oauth-client-info",
  "@/home/<user>/.config/torvalds/oauth_client_info.json",
  # The scopes of the client, and only those: the server offers more,
  # but the OAuth client of the operator carries these four.
  "--static-oauth-client-metadata",
  '{"scope": "https://www.googleapis.com/auth/gmail.readonly https://www.googleapis.com/auth/gmail.compose https://www.googleapis.com/auth/gmail.modify https://www.googleapis.com/auth/gmail.settings.basic"}',
  # A refresh token, so the sign-in is not asked for every hour, and a
  # consent screen, so a token is issued even when the client has been
  # used before.
  "--authorize-param",
  "access_type=offline",
  "--authorize-param",
  "prompt=consent",
]
timeout = 120
enabled = true
# The sentence that bridges the two vocabularies.  It is prepended to
# the description of every tool of this server, and it is what makes the
# tools of the server findable: the server describes its tools in the
# language of the protocol, the model asks in the language of the task.
description = "The Gmail of the operator: the messages, the threads, the drafts and the labels of the mailbox. Search the mail, read a thread, write a draft, send a reply, and file the mail away."
```

### 6.1 The fields, and why each one is there

| Field | Why |
|---|---|
| `name = "gmail"` | the prefix of every tool of this server — `mcp__gmail__search_threads` |
| `transport = "stdio"` | the bridge is a child process; the agent talks to it over its pipes |
| `command = "npx"` | the bridge is run with `npx`, so nothing has to be installed globally |
| `"-y"` | auto-accept the installation of `mcp-remote` on the first run |
| the server URL | the Gmail MCP server |
| `--static-oauth-client-info` | the pre-registered client. The `@` prefix means **read the value from this file** — the secret stays out of the process list, where any other account on the machine could read it |
| `--static-oauth-client-metadata` | the scopes. The value is merged over the defaults of the bridge |
| `access_type=offline` | Google does not recognise the `offline_access` scope; this is the parameter that makes it issue a **refresh token** |
| `prompt=consent` | makes Google issue a token even when the client has been used before |
| `timeout = 120` | seconds a single call may take |
| `enabled = true` | the server is used at all |
| `description` | **the one field that decides whether the tools are found** — see [§ 6.2](#62-the-description-is-the-bridge) |

### 6.2 The `description` is the bridge

The `description` is the one field that is not a field of the protocol, and
it is the one that decides whether the tools of the server are found.

A server describes its tools in the language of the protocol — *toolsets*,
*schemas*, *annotations* — and the model asks in the language of the task —
*mail*, *threads*, *drafts*. The retriever of the agent searches the name
and the description of a tool, so a tool whose description talks about
*toolsets* is invisible to a question about the mail.

The measurement behind this, from the investigation of the MCP interface:

| what the retriever searches | the tools of the server in the eight it hands out |
|---|---|
| the four meta-tools of the server, as the server names them | **0 of 8** |
| the same four, renamed after the server | **2 to 4 of 8** |
| the tools of the server, materialized as tools of the agent | **7 to 8 of 8** |

One sentence of configuration moves the number from zero to two, and the
materialization moves it to seven. The Gmail server exposes **flat** tools —
a plain `tools/list` — so it takes the good branch: the tools are
materialized, handed to the retriever, and found seven to eight times out
of eight.

Write the description in the words of the task, not the words of the
protocol. "Search the mail, read a thread, write a draft" — not "exposes
Gmail API resources".

The mechanism itself is described in
[§ 5 of the MCP Toolkit README](../toolkits/mcp-toolkit/README.md#5-how-the-tools-are-found).

### 6.3 The path must be absolute

The `@` value is read with Node's `readFile`, which does **not** expand `~`
and does not resolve a relative path against the working directory of the
agent. Write the **absolute** path:

```
@/home/<user>/.config/torvalds/oauth_client_info.json
```

---

## 7. The first sign-in

The sign-in happens **once**. The bridge keeps the token and refreshes it
on its own afterwards.

### 7.1 Run the bridge on its own first

Running it outside the agent is the fastest way to see what it does, and it
keeps the browser prompt out of the agent's own output:

```bash
npx -y mcp-remote https://gmailmcp.googleapis.com/mcp/v1 \
  --static-oauth-client-info "@$HOME/.config/torvalds/oauth_client_info.json" \
  --static-oauth-client-metadata '{"scope": "https://www.googleapis.com/auth/gmail.readonly https://www.googleapis.com/auth/gmail.compose https://www.googleapis.com/auth/gmail.modify https://www.googleapis.com/auth/gmail.settings.basic"}' \
  --authorize-param access_type=offline \
  --authorize-param prompt=consent
```

The bridge prints the URL it wants the operator to visit:

```
Please authorize this client by visiting:
https://accounts.google.com/o/oauth2/v2/auth?response_type=code&client_id=...&redirect_uri=http%3A%2F%2Flocalhost%3A21631%2Foauth%2Fcallback&state=...&scope=...&access_type=offline&prompt=consent
```

It also opens a browser by itself. Either way:

1. Open the URL.
2. Sign in as the account whose mailbox the agent should reach.
3. Accept the consent — the screen lists the four scopes.
4. The browser is redirected to `http://localhost:<port>/oauth/callback`,
   which the bridge is listening on, and the token is written.

The bridge then reports:

```
Saving tokens {"hasAccessToken":true,"hasRefreshToken":true,"expiresIn":"3599 seconds"}
Re-authorized with the remote server
```

### 7.2 What was written

```
~/.mcp-auth/mcp-remote-v1/
├── <hash>_tokens.json            the access token and the refresh token
├── <hash>_discovery_state_*.json the OAuth metadata that was discovered
├── <hash>_code_verifier_*.txt    the PKCE verifier of the sign-in
└── <hash>_debug.log              the trace of the sign-in
```

The `<hash>` is derived from the configuration, so a different configuration
gets a different store — and a different OAuth session. Two configurations
tried one after the other leave **two** sets of these files side by side,
which is normal and not a bug.

### 7.3 The sign-in can also be driven from the agent

The agent starts the bridge itself, and the bridge signs in on the first
call that comes back unauthorised. The browser opens at that moment. This
works, but the prompt arrives in the middle of the agent's own output, which
is harder to read — so do [§ 7.1](#71-run-the-bridge-on-its-own-first) first.

---

## 8. Verify

### 8.1 The bridge lists the tools

The bridge has a "client" mode that runs the whole flow and prints the
catalog:

```bash
npx -p mcp-remote@latest mcp-remote-client https://gmailmcp.googleapis.com/mcp/v1
```

A signed-in bridge prints the tools of the server and exits. If it asks for
a sign-in, [§ 7](#7-the-first-sign-in) did not complete.

### 8.2 The agent sees the tools

Start the agent:

```bash
cd <the agent repository>
source .venv/bin/activate
python agent-torvalds.py
```

The tools of the server are **materialized** as tools of the agent, with the
name of the server in front of their own name:

```
mcp__gmail__search_threads
mcp__gmail__get_thread
mcp__gmail__create_draft
mcp__gmail__send_message
...
```

They are handed to the **retriever**, not to the prompt — the model finds
the ones that fit the question, and the catalog is paid for once, at the
start of the session, and never enters the conversation.

To see them in the startup menu, run the agent with `--select` and look for
the **MCP (gmail)** category, or type `\tools` in the TUI.

### 8.3 A first real call

Ask the agent something that needs the mailbox:

> Find the unread messages from the last week and summarise them.

If the tools are found and the token is valid, the answer comes back from
the mailbox.

### 8.4 The process tree, when it is running

The three layers that `ps` shows for one bridge are `npm exec`, a `sh -c`
from npm, and the `node` process — not three servers:

```
python3 agent-torvalds-mw.py
  └─ npm exec mcp-remote https://gmailmcp.googleapis.com/mcp/v1 ...
       └─ sh -c 'mcp-remote' ...
            └─ node .../node_modules/.bin/mcp-remote ...
```

The `node` process is the bridge. Its stdin and stdout are pipes to the
agent, and it holds an **outbound** HTTPS connection to Google — it does not
listen on a port, except for the few seconds of the consent callback.

---

## 9. Use it from the agent

Nothing else is needed — the tools are ordinary tools of the agent, and the
model calls them the way it calls any other.

Two things are worth knowing.

### 9.1 The catalog is read once per session

The tools of a server do not change while the agent runs, and the handshake
is paid once. **A change to `mcp.toml` needs a restart of the agent** to
take effect.

### 9.2 A server that does not answer is a warning, not a failed boot

If the bridge cannot start, or the token is dead and the sign-in cannot
complete, the agent **still starts**. The tools of the other servers are
there, and the log says which server did not answer and why:

```
WARNING  toolkits.mcp-toolkit: The MCP server gmail did not answer: ...
```

---

## 10. The tools

Thirty tools, all prefixed `mcp__gmail__`.

### Reading

| Tool | What it does |
|---|---|
| `search_threads` | search the mailbox — the Gmail query syntax, with pagination |
| `get_thread` | one thread, with its messages |
| `get_message` | one message, with its body |
| `list_drafts` | the drafts of the mailbox |
| `get_draft` | one draft |
| `list_labels` | the labels of the mailbox |
| `list_filters` | the filters of the mailbox |

### Writing

| Tool | What it does |
|---|---|
| `create_draft` | a new draft |
| `update_draft` | change a draft |
| `send_message` | send a message |
| `reply` | reply to a message, in its thread |
| `forward` | forward a message |
| `create_label` | a new label |
| `update_label` | change a label |
| `create_filter` | a new filter |

### Filing

| Tool | What it does |
|---|---|
| `label_message` / `label_thread` | add a label |
| `unlabel_message` / `unlabel_thread` | remove a label |
| `update_message_labels` | add and remove labels in one call |
| `trash_message` / `trash_thread` | move to the trash |
| `untrash_message` / `untrash_thread` | take out of the trash |
| `mark_message_spam` / `mark_thread_spam` | mark as spam |
| `unmark_message_spam` / `unmark_thread_spam` | unmark as spam |
| `apply_sensitive_message_label` / `apply_sensitive_thread_label` | apply the trash or the spam label |

The `messageFormat` parameter of the reading tools chooses how much comes
back: `PLAIN_TEXT` (the default), `FULL_CONTENT` (the HTML body as well),
`MINIMAL` (subject and snippet only), `METADATA_ONLY` (headers only), or
`RAW` (the raw MIME — refused for messages with attachments or a complex
body).

---

## 11. The scopes

The server advertises twenty scopes. The OAuth client of this setup carries
four of them:

| Scope | What it allows |
|---|---|
| `gmail.readonly` | read the mailbox |
| `gmail.compose` | create, change and delete drafts, and send messages and drafts |
| `gmail.modify` | every read and write operation on existing mail — label, archive, trash, spam — except permanent deletion |
| `gmail.settings.basic` | read and change the settings of the mailbox (filters, forwarding) |

The scopes the server offers but this client does not carry:

```
https://mail.google.com/
https://www.googleapis.com/auth/gmail.messages
https://www.googleapis.com/auth/gmail.messages.readonly
https://www.googleapis.com/auth/gmail.messages.modify
https://www.googleapis.com/auth/gmail.messages.delete
https://www.googleapis.com/auth/gmail.drafts
https://www.googleapis.com/auth/gmail.drafts.create
https://www.googleapis.com/auth/gmail.drafts.readonly
https://www.googleapis.com/auth/gmail.labels
https://www.googleapis.com/auth/gmail.labels.create
https://www.googleapis.com/auth/gmail.labels.readonly
https://www.googleapis.com/auth/gmail.send
https://www.googleapis.com/auth/gmail.send.self
https://www.googleapis.com/auth/gmail.metadata
https://www.googleapis.com/auth/gmail.settings.filters
https://www.googleapis.com/auth/gmail.settings.filters.readonly
```

**Adding a scope means a new sign-in.** The scope is part of the identity of
the OAuth session, so changing `--static-oauth-client-metadata` changes the
hash, and the bridge starts a fresh session with no token. The operator is
asked to consent again.

The narrowest set that works is the right one. `gmail.modify` already
covers the labelling and the filing, and `gmail.compose` already covers the
sending — `gmail.send` is not needed for the tools above to work.

---

## 12. Troubleshooting

### 12.1 The agent has no Gmail tools

The file of the servers is missing, or the server is switched off, or the
bridge did not answer.

```bash
# Is the file there, and is the server enabled?
grep -A3 'name = "gmail"' ~/.config/torvalds/mcp.toml

# Is the bridge reachable at all?
npx -p mcp-remote@latest mcp-remote-client https://gmailmcp.googleapis.com/mcp/v1
```

A broken file is a **warning**, not a failed boot — the agent runs without
MCP tools and the log says what it could not read.

### 12.2 The model does not find the tools

The `description` of the server is missing, or it does not name what the
server is about. The retriever searches the name and the description, and
the words of the task have to be in one of them. See
[§ 6.2](#62-the-description-is-the-bridge).

### 12.3 The sign-in never completes

The browser does not open, or the operator cannot reach the callback.

- **Headless machine, or no browser:** use the device-code flow. The bridge
  prints a short code and a URL, and the operator approves it on any other
  machine:

  ```bash
  npx -y mcp-remote https://gmailmcp.googleapis.com/mcp/v1 --device-code
  ```

  The server has to advertise a device authorization endpoint; Google does.

- **The callback port is taken:** the bridge walks up to eight ports from the
  one it derived. If all of them are taken, it fails and says so.

- **The redirect URI is refused:** the client is a **Web application** and
  the exact URI is not registered. Read the `redirect_uri` out of the URL
  the bridge prints and add it to the client — or use a **Desktop app**
  client, which accepts any loopback port.

### 12.4 The token is dead

```bash
rm -rf ~/.mcp-auth
```

Then sign in again ([§ 7](#7-the-first-sign-in)). The store is recreated from
scratch.

### 12.5 The bridge fails to start

- **`npx` cannot fetch the package:** the first run downloads it. Check the
  network, and check that `node --version` is 18 or newer.
- **`npm` warns about the Node version:** it is a warning, not the cause.
  See [§ 3](#3-prerequisites).
- **The client file cannot be read:** the path after `@` must be
  **absolute**. `~` is not expanded.
- **The client file has the wrong shape:** the bridge wants `client_id` and
  `client_secret` at the **top level**. The file downloaded from the
  console nests them under `installed` — see [§ 5](#5-the-oauth-client-file).
- **The secret is in the process list:** the `@` form is the one that keeps
  it out. The inline JSON form puts it in the arguments of the process,
  where any other account on the machine can read it.

### 12.6 The trace of the bridge

The bridge writes a full trace of the sign-in and of every call:

```
~/.mcp-auth/mcp-remote-v1/<hash>_debug.log
```

Add `--debug` to the arguments of the bridge to get one. The trace names the
step that failed — the discovery, the consent, the token exchange, the
refresh. The last line of a run that ended normally is `Shutting down...`.

### 12.7 The agent does not see the change

The catalog is read **once per session**. Restart the agent.

---

## 13. Security

**The client secret is a credential.** `oauth_client_info.json` holds it.
Keep the file at mode `0600`, and keep it out of any repository.

**The token is a credential.** `~/.mcp-auth` holds an access token and a
refresh token for the mailbox. The refresh token is long-lived — it is what
makes the sign-in happen once. The directory belongs to the operator alone;
the bridge creates it `0700` with the files inside it `0600`.

**The agent never sees either.** The bridge owns the token and refreshes it
on its own. The agent asks for a tool; the tool call goes out; the mail
comes back. There is no credential in the prompt, in the context, or in the
log.

**The scopes are the boundary.** The four scopes of this setup reach the
whole mailbox for reading, and the write operations on it. `gmail.modify`
does not include permanent deletion, and `gmail.messages.delete` is not
carried at all.

**A stdio server is arbitrary code.** The agent starts a program of the
operator and gives it the tools of the agent. The servers are **off by
default** — the file is optional and its absence is the "off" state — and
the log says which ones were started.

**Sending is the sharp edge.** The agent can send mail as the operator, to
anyone, with no further confirmation. The tools are ordinary tools of the
agent and the model calls them the way it calls any other. If that is not
wanted, the write tools can be left out of the configuration — the server
block is the only place they are named.

---

## 14. Reference

### 14.1 The files

| Path | What it is |
|---|---|
| `~/.config/torvalds/oauth_client_info.json` | the OAuth client — `client_id` and `client_secret` at the top level, mode `0600` |
| `~/.config/torvalds/mcp.toml` | the server block |
| `~/.mcp-auth/mcp-remote-v1/` | the token store, written by the bridge |

### 14.2 The environment variables

| Variable | What it does |
|---|---|
| `TORVALDS_MCP_CONFIG` | points the agent at another file of MCP servers — for the tests, for a second installation, or for a second set of servers |
| `MCP_REMOTE_CONFIG_DIR` | points the bridge at another credential store |

### 14.3 The commands

```bash
# The bridge on its own — the sign-in, and the trace.
npx -y mcp-remote https://gmailmcp.googleapis.com/mcp/v1 --debug

# The catalog of the server.
npx -p mcp-remote@latest mcp-remote-client https://gmailmcp.googleapis.com/mcp/v1

# The agent.
cd <the agent repository> && source .venv/bin/activate && python agent-torvalds.py

# The tests of the MCP toolkit.
.venv/bin/python -m pytest toolkits/mcp-toolkit/tests/ -q
```

### 14.4 The documents

| | |
|---|---|
| the MCP toolkit of the agent | [`toolkits/mcp-toolkit/README.md`](../toolkits/mcp-toolkit/README.md) |
| the design of the client | [`docs/proposals/torvalds-mcp-client.md`](proposals/torvalds-mcp-client.md) |
| the bridge | <https://github.com/punkpeye/mcp-remote> |
| the Gmail MCP server | <https://gmailmcp.googleapis.com/mcp/v1> |
| the MCP specification | <https://modelcontextprotocol.io> |
