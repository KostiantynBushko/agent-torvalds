# Gmail MCP — setup and configuration

A step-by-step guide to wiring the **Gmail remote MCP server** into the
agent, so the agent can search the mailbox, read threads, write drafts and
send mail.

The agent reaches the server **directly**. Its MCP client speaks Streamable
HTTP and runs the OAuth flow itself, so there is no bridge, no Node, and no
package downloaded from the registry at the moment of a tool call.

```text
  agent-torvalds
       │  MCP over Streamable HTTP + Bearer token
       ▼
  https://gmailmcp.googleapis.com/mcp/v1
       │
       ▼
  Gmail
```

The consequence that matters: **the sign-in is the agent's own.** The
toolkit mints the token, keeps it in a file of its own, and refreshes it
before it expires. The agent asks for a tool, the tool call goes out, the
mail comes back.

The module reference for the client itself — the transports, the config
format, the way the tools are materialized — is
[`toolkits/mcp-toolkit/README.md`](../toolkits/mcp-toolkit/README.md). This
page is the *end-user* reference for one particular server.

> **If you have read an earlier version of this page.** The server used to
> be reached through `mcp-remote`, a Node program that translated stdio on
> one side to Streamable HTTP on the other and held the token. The toolkit
> now speaks HTTP and OAuth on its own, so the bridge is gone: an
> installation that still names `npx` in its server block is described by
> [§ 12.7](#127-the-agent-still-starts-the-bridge).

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

```text
https://gmailmcp.googleapis.com/mcp/v1
```

It speaks the Model Context Protocol over Streamable HTTP and authenticates
with OAuth 2.0 against Google.

The agent's MCP client speaks HTTP and, since this feature, carries the
OAuth flow: it walks the discovery, sends the operator through the consent
screen, redeems the code, keeps the token and refreshes it. The flow lives
in `toolkits/mcp-toolkit/oauth.py`, and the server block turns it on with
`auth = "oauth"` and nothing else.

What the agent does **not** do is sign in behind the operator's back. A
server that wants a credential is reached with the token the operator
granted earlier; if there is no token, the tool call comes back with the
message that names the command to run — see [§ 7](#7-the-first-sign-in).

---

## 2. How it fits together

Three pieces, and each one lives in a different place:

| Piece | Where it lives | What it is |
|---|---|---|
| the **OAuth client** | `~/.config/torvalds/oauth_client_info.json` | the `client_id` and the `client_secret` of the Google Cloud project |
| the **server block** | `~/.config/torvalds/mcp.toml` | the `[[servers]]` entry: the URL, the flow, the issuer, the scopes, the description |
| the **token** | `~/.config/torvalds/oauth/gmail.json` | written at the first sign-in, refreshed by the agent afterwards |

The agent reads all three. The first two are the operator's configuration;
the third is written and read by the toolkit alone, and it is the only file
of the three that changes while the agent runs.

The MCP toolkit itself is part of the agent repository and needs no
configuration of its own — see
[`toolkits/mcp-toolkit/README.md`](../toolkits/mcp-toolkit/README.md) for the
module reference.

---

## 3. Prerequisites

| | |
|---|---|
| **A Google account** | the account whose mailbox the agent will reach |
| **The agent repository** | with its virtual environment set up — see the [README](../README.md) |
| **A browser on this machine** | the first sign-in opens one. A machine without a browser needs the sign-in moved to another machine — see [§ 12.3](#123-the-browser-does-not-open) |

No Node, no npm, no package from the registry. The client is a Python
module of this repository, and the only dependency it adds is the one the
toolkit already has.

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
> The sign-in listens on the loopback and lets the **kernel** choose the
> port, so the redirect URI carries a number that is not known in advance
> and changes from one sign-in to the next. A **Desktop app** client is a
> native client: Google accepts a loopback redirect
> (`http://127.0.0.1:<any port>/callback`) without the port being
> registered, so the flow works every time.
>
> A **Web application** client requires the exact redirect URI to be
> registered, port included. With a kernel-chosen port that is a
> contradiction, so this setup does not work with that client type.

### 4.5 Download the client

Press **Download JSON** on the new credential. The file is named
`client_secret_<project-number>.apps.googleusercontent.com.json`.

---

## 5. The OAuth client file

The agent reads the file the console gave you, **as it is**. The two fields
it needs sit under an `installed` key, and the client looks there:

```json
{
  "installed": {
    "client_id": "<project-number>.apps.googleusercontent.com",
    "client_secret": "<the client secret>",
    "redirect_uris": ["http://localhost"]
  }
}
```

A file written by hand, with the two fields at the top level, is accepted as
well — the client looks at the top level first, then under `installed`, then
under `web`:

```json
{
  "client_id": "<project-number>.apps.googleusercontent.com",
  "client_secret": "<the client secret>"
}
```

Put it where the server block points, and take the secret out of reach of
the other accounts of the machine:

```bash
mkdir -p ~/.config/torvalds
install -m 600 \
  ~/Downloads/client_secret_<project-number>.apps.googleusercontent.com.json \
  ~/.config/torvalds/oauth_client_info.json
```

The `chmod`/`install -m` matters: the file carries a **client secret**. See
[§ 13](#13-security).

---

## 6. The server block in `mcp.toml`

The MCP servers of the agent live in a file of their own, next to the
configuration of the agent:

```text
~/.config/torvalds/mcp.toml
```

The file is **optional** — without it the agent has no MCP tools and runs as
it does today. The absence of the file *is* the "off" state.

Add this block:

```toml
[[servers]]
name = "gmail"
transport = "http"
url = "https://gmailmcp.googleapis.com/mcp/v1"
# The credential.  `oauth` means the toolkit mints and refreshes the
# bearer token; the file is the registration of the agent with the
# authorization server, readable by the operator alone.
auth = "oauth"
oauth_client_info = "~/.config/torvalds/oauth_client_info.json"
authorization_server = "https://accounts.google.com"
# The scopes of the client, and only those: the server offers more, but
# the OAuth client of the operator carries these four.
scopes = [
  "https://www.googleapis.com/auth/gmail.readonly",
  "https://www.googleapis.com/auth/gmail.compose",
  "https://www.googleapis.com/auth/gmail.modify",
  "https://www.googleapis.com/auth/gmail.settings.basic",
]
# A refresh token, so the sign-in is not asked for every hour, and a
# consent screen, so a token is issued even when the client has been
# used before.
auth_params = { access_type = "offline", prompt = "consent" }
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
| `transport = "http"` | the server is reached over the network; there is no child process |
| `url` | the Gmail MCP server |
| `auth = "oauth"` | the toolkit runs the flow, keeps the token, refreshes it |
| `oauth_client_info` | the pre-registered client. The `~` **is** expanded here, and so is an absolute path — see [§ 6.4](#64-the-paths-are-expanded) |
| `authorization_server` | the issuer. Google does not let itself be discovered — see [§ 6.3](#63-the-issuer-must-be-named) |
| `scopes` | the four the client carries; the consent screen lists them |
| `auth_params` | extra parameters of the consent screen: `access_type=offline` is what makes Google issue a **refresh token**, `prompt=consent` is what makes it reissue one on a repeat sign-in |
| `timeout = 120` | seconds a single call may take |
| `enabled = true` | the server is used at all |
| `description` | **the one field that decides whether the tools are found** — see [§ 6.2](#62-the-description-is-the-bridge) |

The token file is not configured: it is derived from the name of the server
and lives in `~/.config/torvalds/oauth/<name>.json`.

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

### 6.3 The issuer must be named

`authorization_server` is not decoration. The protocol lets a client find
the issuer from the server: an unauthenticated request comes back `401`,
and the `WWW-Authenticate` header names the metadata of the protected
resource, which names the authorization servers, which publish their
endpoints.

**Google does not do this.** Its endpoint answers an unauthenticated
`initialize` with `200` and asks for a token only on `tools/call` — there is
no `401` to read, so there is nothing to discover. Measured, on this
machine:

```text
discovery without the issuer -> The server answered 200 without naming
                                 the metadata of its authorization server
discovery with the issuer    -> authorization_endpoint: https://accounts.google.com/o/oauth2/v2/auth
                                token_endpoint        : https://oauth2.googleapis.com/token
```

So write the issuer out. A server that *does* answer `401` needs no such
line, and the field stays optional.

### 6.4 The paths are expanded

`~` is expanded by the agent, and a relative path is expanded too — an
absolute path is the one that never surprises anyone:

```text
oauth_client_info = "~/.config/torvalds/oauth_client_info.json"
oauth_client_info = "/home/<user>/.config/torvalds/oauth_client_info.json"
```

---

## 7. The first sign-in

The sign-in happens **once**. Afterwards the agent keeps the token and
refreshes it on its own.

### 7.1 Run it once, from the root of the repository

```bash
python -c "from toolkits.mcp_toolkit.oauth import main; raise SystemExit(main())" --server gmail
```

The command is spelled this way on purpose: the package directory is
hyphenated (`mcp-toolkit`), the import hook maps it to
`toolkits.mcp_toolkit`, and `runpy` will not execute that name as
`__main__` — so `python -m` resolves for the agent and not for the operator.

### 7.2 What it prints

```text
The MCP server needs a sign-in: open https://accounts.google.com/o/oauth2/v2/auth?...&code_challenge_method=S256
```

It also opens the browser. If the browser does not start, the address is
repeated as a **warning** — copy it out of the terminal and open it by hand:

```text
The browser was not opened.  Open this address by hand to finish the sign-in:

    https://accounts.google.com/o/oauth2/v2/auth?...
```

Either way:

1. Open the URL.
2. Sign in as the account whose mailbox the agent should reach.
3. Accept the consent — the screen lists the four scopes.
4. The browser is redirected to `http://127.0.0.1:<port>/callback`, which
   the command is listening on, and the token is written.

The command then reports:

```text
The MCP server gmail is signed in; the token is kept at ~/.config/torvalds/oauth/gmail.json
```

### 7.3 What was written

```text
~/.config/torvalds/oauth/
├── gmail.json                    the access token, the refresh token, the expiry, the scopes granted
```

The directory is created `0700` and the file `0600`, through a temporary
file with the same mode — a token is never briefly world-readable. The
write is atomic, so a sign-in interrupted in the middle leaves the previous
token in place rather than a half-written file.

### 7.4 The agent never starts a sign-in by itself

A sign-in that opens a browser in the middle of a turn is a surprise, so the
provider the agent builds is **not interactive**. When a tool call comes back
unauthorised, the operator sees the reason and the command:

```text
The MCP server gmail needs a sign-in, and this provider was not allowed to start one. Run this from the root of the repository:

    python -c "from toolkits.mcp_toolkit.oauth import main; raise SystemExit(main())" --server gmail
```

That is the whole failure mode: mail stops, the rest of the agent keeps
working, and the fix is one command.

---

## 8. Verify

### 8.1 The server answers, and the tools are listed

```bash
python -c "
from toolkits.mcp_toolkit.config import read_servers, default_config_path
from toolkits.mcp_toolkit import McpServer
cfg = [s for s in read_servers(default_config_path()) if s.name == 'gmail'][0]
srv = McpServer(cfg); srv.connect()
print(len(srv.list_tools()), 'tools')
"
```

Thirty tools, and — this is the trap — the listing needs **no token**:
Google answers `initialize` and `tools/list` without one. A healthy catalog
is not a working installation. The call is what proves it:

```bash
python -c "
import json
from toolkits.mcp_toolkit.config import read_servers, default_config_path
from toolkits.mcp_toolkit import McpServer
cfg = [s for s in read_servers(default_config_path()) if s.name == 'gmail'][0]
srv = McpServer(cfg); srv.connect()
out = json.loads(srv.call_tool('list_labels', {})['content'][0]['text'])
print(len(out['labels']), 'labels')
"
```

Nineteen labels and no error means the token is real and the mailbox is
reachable.

### 8.2 The agent sees the tools

Start the agent:

```bash
cd <the agent repository>
source .venv/bin/activate
python agent-torvalds.py
```

The tools of the server are **materialized** as tools of the agent, with the
name of the server in front of their own name:

```text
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

There is nothing to look for. The server is reached over the network from
the agent's own process: no `npx`, no `node`, no child at all.

```bash
pgrep -af 'mcp-remote'   # prints nothing
```

An HTTPS connection to `gmailmcp.googleapis.com` is all there is to see,
and it is held by the agent itself.

### 8.5 The token refreshes without the operator

The token expires in about an hour, and the refresh token is what keeps the
sign-in from happening again. To watch it happen, push the expiry into the
past and make a call:

```bash
python -c "
import json, os, time
p = os.path.expanduser('~/.config/torvalds/oauth/gmail.json')
d = json.load(open(p)); d['expires_at'] = time.time() - 60
json.dump(d, open(p, 'w'))
"
```

The next call logs `The token of the MCP server gmail was refreshed`,
rewrites the file with a new access token and a fresh expiry, and returns
the mail. **No consent screen** — that is the point of `access_type=offline`.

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

If the server cannot be reached, or the configuration cannot be read, the
agent **still starts**. The tools of the other servers are there, and the
log says which server did not answer and why:

```text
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

```text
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

**Adding a scope means a new sign-in.** The token file records the scopes
that were actually granted, and the refresh cannot widen them: Google
reissues a token for what was consented to and no more. Add the scope to
`scopes`, run the sign-in again ([§ 7.1](#71-run-it-once-from-the-root-of-the-repository)),
and the new consent replaces the old one — `prompt=consent` is what makes
the screen appear even though the client has been used before.

The narrowest set that works is the right one. `gmail.modify` already
covers the labelling and the filing, and `gmail.compose` already covers the
sending — `gmail.send` is not needed for the tools above to work.

---

## 12. Troubleshooting

### 12.1 The agent has no Gmail tools

The file of the servers is missing, or the server is switched off, or the
block does not parse.

```bash
# Is the file there, and is the server enabled?
grep -A3 'name = "gmail"' ~/.config/torvalds/mcp.toml

# Does it load, and what does the client make of it?
python -c "
from toolkits.mcp_toolkit.config import read_servers, default_config_path
for s in read_servers(default_config_path()): print(s.name, s.transport, s.auth)
"
```

A broken file is a **warning**, not a failed boot — the agent runs without
MCP tools and the log says what it could not read.

### 12.2 The model does not find the tools

The `description` of the server is missing, or it does not name what the
server is about. The retriever searches the name and the description, and
the words of the task have to be in one of them. See
[§ 6.2](#62-the-description-is-the-bridge).

### 12.3 The browser does not open

The address is printed either way — as an info line, and again as a warning
when the browser refuses to start. Copy it into a browser **on the machine
that runs the command**: the callback goes to `http://127.0.0.1:<port>`, so
a browser on another machine cannot complete it.

The port is chosen by the kernel, so nothing has to be registered and
nothing can be taken: there is no "port is busy" failure in this flow.

### 12.4 The sign-in ends with an error about discovery

```text
The server at https://gmailmcp.googleapis.com/mcp/v1 answered 200 without
naming the metadata of its authorization server; set authorization_server
for this server in the file of the MCP servers.
```

`authorization_server` is missing from the block. Google does not answer
`401` to an unauthenticated request, so there is no pointer to follow —
write the issuer out ([§ 6.3](#63-the-issuer-must-be-named)).

### 12.5 The token is dead, or the wrong account signed in

```bash
rm ~/.config/torvalds/oauth/gmail.json
```

Then sign in again ([§ 7](#7-the-first-sign-in)). The file is recreated from
scratch, and the consent screen lets the operator pick a different account.

A refused refresh looks the same as a dead token, and the agent treats it
that way: it does not crash, it does not retry forever, it reports the
sign-in message.

### 12.6 The client file is refused

- **It cannot be read:** check the path in `oauth_client_info`. `~` is
  expanded, a typo is not.
- **The shape is not recognised:** the file must carry `client_id` and
  `client_secret`, at the top level or under `installed` or `web`. The file
  downloaded from the console is fine as it is — see [§ 5](#5-the-oauth-client-file).
- **The secret has the wrong mode:** `chmod 600` it. The agent does not
  refuse to read it, and it should not be readable by anyone else.

### 12.7 The agent still starts the bridge

The block still says `transport = "stdio"` and `command = "npx"`. Replace it
with the block in [§ 6](#6-the-server-block-in-mcptoml). Nothing else has to
be undone: the token the bridge kept in `~/.mcp-auth` is a different
registration and is simply abandoned, and the directory can be deleted.

Two things worth knowing while the bridge's leftovers are still on disk:

- the mailbox lists an authorised application for it, in
  <https://myaccount.google.com/permissions> — revoking it is the
  operator's call, not the agent's;
- `~/.mcp-auth` also holds `mcp-remote`'s trace logs, some of them tens of
  kilobytes, written for a program that no longer runs.

### 12.8 The agent does not see the change

The catalog is read **once per session**. Restart the agent.

---

## 13. Security

**The client secret is a credential.** `oauth_client_info.json` holds it.
Keep the file at mode `0600`, and keep it out of any repository.

**The token is a credential, and it is now the agent's.** The previous
setup kept it inside the bridge, and the agent never held it. The agent now
mints it, keeps it in `~/.config/torvalds/oauth/gmail.json` (`0700`
directory, `0600` file) and reads it on every refresh — which means it lives
in the memory of the agent's process while the agent runs. That is the price
of not running a third-party program in the middle, and it is worth stating
plainly rather than inheriting the old sentence.

**The refresh token is long-lived.** It is what makes the sign-in happen
once. If it leaks, the mailbox is reachable until it is revoked — revoke it
at <https://myaccount.google.com/permissions>, which kills every token of
this client at once.

**Nothing from the registry runs in the middle.** The bridge was a package
fetched by a caret range at the moment of a call, and it held the
credential. The client is now a module of this repository, reviewed like the
rest of it. The trade is not free — the agent does more, so the agent has
more to get wrong — but what it does is in the diff.

**The scopes are the boundary.** The four scopes of this setup reach the
whole mailbox for reading, and the write operations on it. `gmail.modify`
does not include permanent deletion, and `gmail.messages.delete` is not
carried at all.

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
| `~/.config/torvalds/oauth_client_info.json` | the OAuth client — `client_id` and `client_secret`, mode `0600` |
| `~/.config/torvalds/mcp.toml` | the server block |
| `~/.config/torvalds/oauth/gmail.json` | the token store, written by the toolkit: access token, refresh token, expiry, scopes |
| `~/.mcp-auth/` | leftovers of the bridge, if it was ever used — safe to delete, see [§ 12.7](#127-the-agent-still-starts-the-bridge) |

### 14.2 The environment variables

| Variable | What it does |
|---|---|
| `TORVALDS_MCP_CONFIG` | points the agent at another file of MCP servers — for the tests, for a second installation, or for a second set of servers |

### 14.3 The commands

```bash
# The sign-in, and the only command that opens a browser.
cd <the agent repository>
python -c "from toolkits.mcp_toolkit.oauth import main; raise SystemExit(main())" --server gmail

# The catalog of the server, and a real call.
python -c "
from toolkits.mcp_toolkit.config import read_servers, default_config_path
from toolkits.mcp_toolkit import McpServer
cfg = [s for s in read_servers(default_config_path()) if s.name == 'gmail'][0]
srv = McpServer(cfg); srv.connect()
print(len(srv.list_tools()), 'tools')
"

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
| the Gmail MCP server | <https://gmailmcp.googleapis.com/mcp/v1> |
| the MCP specification | <https://modelcontextprotocol.io> |
| the OAuth metadata of Google | <https://accounts.google.com/.well-known/oauth-authorization-server> |
