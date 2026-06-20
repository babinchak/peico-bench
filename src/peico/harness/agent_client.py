"""The bench↔agent contract (in-process form).

An agent implementation is anything the bench can drive turn by turn. The bench
provisions a session :class:`Environment` and hands it to a **factory** the agent
exposes; the factory returns an :class:`AgentClient` bound to that environment.
The bench then calls ``welcome()`` (the rep speaks first) and ``respond(...)`` for
each customer turn (doc 08, "Session lifecycle").

There is no static dependency from the bench to any agent: the factory is resolved
at runtime by import path (``module:function``). Remotely, the same two calls
become HTTP requests to a registered agent endpoint — same contract, new wires.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Protocol, runtime_checkable

from .environment import Environment


@dataclass
class AgentReply:
    """One rep turn: the message to the customer plus optional, display-only extras.

    ``trace_url`` is a fully-formed link to *this turn's* trace in whatever backend
    the agent uses (Langfuse, LangSmith, Phoenix, …). The agent builds the whole
    URL; the bench only renders it in the run report. ``None`` means "no link"
    (the agent isn't instrumented, or this turn had no model calls).
    """

    message: str
    terminate: bool = False
    trace_url: str | None = None
    trace: list | None = None  # opaque, optional, display-only


@runtime_checkable
class AgentClient(Protocol):
    def welcome(self) -> AgentReply:
        """Return the rep's opening turn (the rep speaks first)."""
        ...

    def respond(self, customer_message: str) -> AgentReply:
        """Handle one customer turn and return the rep's reply."""
        ...

    # Optional: an agent MAY also expose ``session_trace_url() -> str | None``,
    # a link to the whole-conversation view (e.g. a Langfuse Session) for the
    # session bound at construction. The bench calls it via ``getattr`` if present
    # and renders the link in the report; agents that don't trace can omit it.


# A factory maps a session environment to a ready agent client.
AgentFactory = Callable[[Environment], AgentClient]
