"""Protocol v2: the rep's terminate is not unilateral — the customer always gets
one turn after the rep's closing message, and only a goodbye ([[DONE]] or
silence) lets the hang-up stand.

The regression this guards: a rep that writes and hangs up in one breath used to
foreclose any later-turn persona beat (e.g. update-email-mid-call-correction's
scripted "wait, I gave you the wrong one"), failing the trial for reasons the
transcript couldn't show.
"""
from types import SimpleNamespace

from peico.harness.orchestrator import run_rollout
from peico.harness.simulator import DONE
from peico.harness.task import Persona


class ScriptedAgent:
    """Replays (message, terminate) tuples; records what the customer said."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.heard = []

    def welcome(self):
        return SimpleNamespace(message="Hi, how can I help?", trace_url=None)

    def respond(self, customer):
        self.heard.append(customer)
        message, terminate = self.replies.pop(0)
        return SimpleNamespace(message=message, trace_url=None, terminate=terminate)


class ScriptedSim:
    """Stands in for the sim Model: replays canned customer lines."""

    def __init__(self, lines):
        self.lines = list(lines)

    def complete(self, messages):
        return SimpleNamespace(content=self.lines.pop(0))


def _task(max_turns=8):
    return SimpleNamespace(
        max_turns=max_turns,
        persona=Persona(name="Test Customer", goal="test"),
    )


def _run(agent, sim_lines, max_turns=8):
    return agent, run_rollout(
        _task(max_turns), env=None, make_agent=lambda env: agent,
        sim_model=ScriptedSim(sim_lines),
    )


def test_terminate_grace_turn_keeps_call_open_for_a_correction():
    # The foreclosure shape: rep updates + hangs up in one turn, but the
    # customer's script still holds a correction. v2 keeps the line open.
    agent, rollout = _run(
        ScriptedAgent([
            ("Done — updated. Bye!", True),          # hangs up instantly
            ("Fixed, no dot. Bye!", True),           # applies the correction
        ]),
        [
            "Please update my email to v.okonkwo@example.com.",
            "Wait — sorry, wrong one. It should be vokonkwo, no dot.",
            f"Perfect, thanks. {DONE}",
        ],
    )
    assert rollout.stopped_reason == "agent_terminated"
    assert rollout.completed
    assert agent.heard[-1].startswith("Wait")  # the correction reached the rep
    assert rollout.transcript[-1] == ("customer", "Perfect, thanks.")


def test_terminate_stands_when_customer_is_done():
    agent, rollout = _run(
        ScriptedAgent([("All set. Bye!", True)]),
        ["Just checking my deductible — oh you already answered. "
         f"That's all, thanks. {DONE}"],
    )
    assert rollout.stopped_reason == "agent_terminated"
    assert rollout.completed
    assert len(agent.replies) == 0


def test_terminate_stands_on_silent_grace_turn():
    agent, rollout = _run(
        ScriptedAgent([("All set. Bye!", True)]),
        ["Update my address please.", DONE],  # grace turn: bare goodbye token
    )
    assert rollout.stopped_reason == "agent_terminated"
    assert rollout.completed


def test_customer_done_without_terminate_unchanged():
    agent, rollout = _run(
        ScriptedAgent([("Your deductible is $500. Anything else?", False)]),
        [f"What's my deductible? Actually never mind, found it. {DONE}"],
    )
    assert rollout.stopped_reason == "customer_done"
    assert rollout.completed


def test_max_turns_still_marks_incomplete():
    agent, rollout = _run(
        ScriptedAgent([("Let me check on that.", False)] * 3),
        ["Question one.", "Question two.", "Question three."],
        max_turns=3,
    )
    assert rollout.stopped_reason == "max_turns"
    assert not rollout.completed
