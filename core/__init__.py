"""
The runtime core of the agent.

The core holds the parts of the agent that are **not** a toolkit: the
library half of the runtime, the things that the toolkits and the
adapters share.

Every module of the core is a **plain Python library**.  None of them
imports LlamaIndex, none of them knows about an agent framework, and
none of them needs one - they are the layer that an application with or
without an agent framework can use.

The first module of the core is :mod:`core.proc`: the reader of the
process tree of the agent, the CPU and the memory it costs, and the
machine it runs on.

The second is :mod:`core.web_search`: the search of the web, the
providers that answer it, the transport they read and the two seams a
new engine attaches to.

The third is :mod:`core.web_browser`: a page the agent can read - a URL
in, a title, the readable content as Markdown and a numbered set of
targets out.  It begins where the search ends, at the pointer the search
returns, and it is the module whose fetch layer a rendering backend is
expected to replace without the reading of the page moving.

The fourth is :mod:`core.shell`: the operator's own route to the shell - a
line typed by a person, run as it is typed, with its output streamed as it
is written, its working directory carried from one line to the next and no
terminal of its own.  It is the module the two interfaces of the agent share:
the multi-window console draws it, and the classic CLI gives it the line of
its REPL, because the module knows nothing of a pane.

Category: Core
Retriever Keywords: core, runtime, library, process, telemetry, search,
    browser, page, shell, command line
"""
