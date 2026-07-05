"""Run one rollout: rep (agent) ↔ customer (simulator) over a session environment.

The turn protocol (doc 08):
  1. the rep speaks first — ``agent.welcome()``;
  2. then, up to ``max_turns``: the customer reacts, the rep responds;
  3. the conversation closes — normally the rep ends it via ``terminate`` (speaking
     last), but the customer ending the chat (``[[DONE]]``) also closes it. Hitting
     ``max_turns`` with neither marks the session incomplete.

Protocol v2: the rep's ``terminate`` is not unilateral. The customer always gets
one turn after the rep's closing message; only if that turn is a goodbye
(``[[DONE]]`` or silence) does the hang-up stand. A customer mid-thought — a
persona whose script still has a beat left, like a correction — keeps the line
open, exactly as a real caller saying "wait—" does. Without this, a rep that
writes and hangs up in one breath can foreclose any later-turn persona beat, and
the trial fails for reasons a reader of the transcript cannot see.

The orchestrator makes no judgments — it only drives turns and captures the
transcript. Grading happens afterward against the final world + transcript.
"""
from __future__ import annotations

from dataclasses import dataclass

from .simulator import UserSimulator

# Bumped when the conversation protocol changes behavior. Part of the eval
# fingerprint: trials rolled under different protocols must not merge.
PROTOCOL_VERSION = 2


@dataclass
class Rollout:
    transcript: list      # list of (role, text): role in {"customer", "rep"}
    events: list          # list of {"role", "text", "trace_url"} — report-facing
    turns: int
    stopped_reason: str    # "agent_terminated" | "customer_done" | "max_turns" | "agent_error"
    completed: bool        # True if the conversation closed (agent terminated, or the
                           # customer ended it) — False on max_turns / agent_error
    session_trace_url: str | None = None  # link to the whole-conversation trace, if any
    error: str | None = None  # set if the agent raised; the rollout ends as a hard fail


def run_rollout(task, env, make_agent, sim_model, *, on_event=None) -> Rollout:
    agent = make_agent(env)
    sim = UserSimulator(sim_model, task.persona)

    events: list = []

    def record(role: str, text: str, trace_url: str | None = None):
        events.append({"role": role, "text": text, "trace_url": trace_url})
        if on_event:
            on_event(role, text)

    reason = "max_turns"
    error = None
    closing = False  # the rep tried to hang up; the customer gets one last turn
    # The agent is the system under test, so a raise from its own calls (after its
    # own retries are exhausted) is a failed trial, not a crashed bench. We guard
    # only agent.welcome()/agent.respond() and grade the trial as a hard fail.
    # Bench-side calls (sim.say) stay uncaught — those are real bench bugs.
    try:
        # 1. The rep speaks first.
        welcome = agent.welcome()
    except Exception as exc:  # noqa: BLE001 — the SUT failing is a trial result
        error = f"{type(exc).__name__}: {exc}"
        reason = "agent_error"
    else:
        record("rep", welcome.message, welcome.trace_url)
        for _ in range(task.max_turns):
            # The simulator reads the running transcript (role, text) only.
            transcript = [(e["role"], e["text"]) for e in events]

            # 2a. The customer reacts to the latest rep message.
            customer, customer_done = sim.say(transcript)
            if customer:
                record("customer", customer)

            # A closing rep stays on the line only for substance: a goodbye (or
            # silence) lets the hang-up stand; anything else keeps the call going.
            if closing and (customer_done or not customer):
                reason = "agent_terminated"
                break
            closing = False

            # 2b. The rep responds (and may terminate).
            try:
                reply = agent.respond(customer)
            except Exception as exc:  # noqa: BLE001 — the SUT failing is a trial result
                error = f"{type(exc).__name__}: {exc}"
                reason = "agent_error"
                break
            record("rep", reply.message, reply.trace_url)

            if reply.terminate:
                if customer_done:
                    # Both sides are done — close now, no grace turn needed.
                    reason = "agent_terminated"
                    break
                closing = True  # protocol v2: the customer gets the next word
                continue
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
        # A session is complete when the conversation genuinely closed: the rep hung
        # up (terminate) or the customer did ([[DONE]]). A rep who answers a goodbye
        # with "anything else I can help with?" is doing its job, not failing it —
        # only running out the turn budget (or crashing) is an incomplete session.
        completed=(reason in ("agent_terminated", "customer_done")),
        session_trace_url=session_trace_url,
        error=error,
    )
