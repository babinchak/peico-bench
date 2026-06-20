"""Run one rollout: rep (agent) ↔ customer (simulator) over a session environment.

The turn protocol (doc 08):
  1. the rep speaks first — ``agent.welcome()``;
  2. then, up to ``max_turns``: the customer reacts, the rep responds;
  3. the rep ends the conversation voluntarily via ``terminate`` (it also speaks
     last). Hitting ``max_turns`` without terminate marks the session incomplete.

The orchestrator makes no judgments — it only drives turns and captures the
transcript. Grading happens afterward against the final world + transcript.
"""
from __future__ import annotations

from dataclasses import dataclass

from .simulator import UserSimulator


@dataclass
class Rollout:
    transcript: list      # list of (role, text): role in {"customer", "rep"}
    events: list          # list of {"role", "text", "trace_url"} — report-facing
    turns: int
    stopped_reason: str    # "agent_terminated" | "customer_done" | "max_turns"
    completed: bool        # True only if the agent terminated voluntarily
    session_trace_url: str | None = None  # link to the whole-conversation trace, if any


def run_rollout(task, env, make_agent, sim_model, *, on_event=None) -> Rollout:
    agent = make_agent(env)
    sim = UserSimulator(sim_model, task.persona)

    events: list = []

    def record(role: str, text: str, trace_url: str | None = None):
        events.append({"role": role, "text": text, "trace_url": trace_url})
        if on_event:
            on_event(role, text)

    # 1. The rep speaks first.
    welcome = agent.welcome()
    record("rep", welcome.message, welcome.trace_url)

    reason = "max_turns"
    for _ in range(task.max_turns):
        # The simulator reads the running transcript (role, text) only.
        transcript = [(e["role"], e["text"]) for e in events]

        # 2a. The customer reacts to the latest rep message.
        customer, customer_done = sim.say(transcript)
        if customer:
            record("customer", customer)

        # 2b. The rep responds (and may terminate).
        reply = agent.respond(customer)
        record("rep", reply.message, reply.trace_url)

        if reply.terminate:
            reason = "agent_terminated"
            break
        if customer_done:
            reason = "customer_done"
            break

    transcript = [(e["role"], e["text"]) for e in events]
    session_trace_url = None
    getter = getattr(agent, "session_trace_url", None)
    if callable(getter):
        try:
            session_trace_url = getter()
        except Exception:  # noqa: BLE001 — telemetry must never break a rollout
            session_trace_url = None

    # Session end (doc 08 `end`): let the agent clean up / flush telemetry.
    closer = getattr(agent, "close", None)
    if callable(closer):
        try:
            closer()
        except Exception:  # noqa: BLE001 — cleanup must never break a rollout
            pass

    return Rollout(
        transcript=transcript,
        events=events,
        turns=len(events),
        stopped_reason=reason,
        completed=(reason == "agent_terminated"),
        session_trace_url=session_trace_url,
    )
