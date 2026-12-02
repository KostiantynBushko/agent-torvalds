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

Category: Core
Retriever Keywords: core, runtime, library, process, telemetry
"""
