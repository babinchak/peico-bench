"""Render a run's results to a standalone HTML scorecard.

This is the bench's *outcome* report: per trial, the two gates, whether the agent
terminated, the full transcript, and — when the agent reported them — deep links
to the per-turn and whole-session traces in the agent's own telemetry backend.

The bench never builds those links or knows what backend they point at: the agent
hands over fully-formed URLs through the contract (``AgentReply.trace_url`` and the
optional ``session_trace_url()``) and we only render the strings. Process metrics
(tokens, cost, latency) deliberately live in that backend, not here — this report
is the scorecard; the trace links are the door to the process view.
"""
from __future__ import annotations

import html
from pathlib import Path

_CSS = """
:root { color-scheme: light dark; }
* { box-sizing: border-box; }
body { font: 15px/1.5 -apple-system, Segoe UI, Roboto, sans-serif; margin: 0;
  background: #0f1115; color: #e6e6e6; }
.wrap { max-width: 920px; margin: 0 auto; padding: 32px 20px 80px; }
h1 { font-size: 22px; margin: 0 0 4px; }
.sub { color: #9aa0a6; font-size: 13px; margin: 0 0 24px; }
.summary { display: flex; gap: 24px; flex-wrap: wrap; align-items: baseline;
  padding: 16px 20px; background: #171a21; border: 1px solid #262b36;
  border-radius: 10px; margin-bottom: 28px; }
.score { font-size: 28px; font-weight: 700; }
.score.ok { color: #4caf50; } .score.bad { color: #ef5350; }
.meta { color: #9aa0a6; font-size: 13px; }
.meta code { color: #cdd3dc; }
.trial { border: 1px solid #262b36; border-radius: 10px; margin-bottom: 20px;
  overflow: hidden; }
.trial > header { display: flex; gap: 12px; align-items: center;
  padding: 12px 18px; background: #171a21; border-bottom: 1px solid #262b36; }
.badge { font-size: 12px; font-weight: 700; padding: 2px 9px; border-radius: 999px; }
.badge.pass { background: #1b3a23; color: #6bd47e; }
.badge.fail { background: #3a1b1b; color: #ef8b8b; }
.badge.warn { background: #3a331b; color: #e6c86b; }
.trial h2 { font-size: 15px; margin: 0; font-weight: 600; }
.trial .right { margin-left: auto; font-size: 13px; }
.trial .right a { color: #7aa2f7; text-decoration: none; }
.trial .right a:hover { text-decoration: underline; }
.checks { padding: 12px 18px; border-bottom: 1px solid #262b36; }
.check { display: flex; gap: 8px; align-items: baseline; padding: 3px 0; font-size: 13px; }
.check .mk { font-weight: 700; }
.check .mk.ok { color: #6bd47e; } .check .mk.no { color: #ef8b8b; }
.check .nm { color: #cdd3dc; font-weight: 600; }
.check .dt { color: #9aa0a6; white-space: pre-wrap; }
.tag { font-size: 11px; color: #9aa0a6; border: 1px solid #333a47; border-radius: 4px;
  padding: 0 5px; }
.err { margin: 0 18px 14px; padding: 10px 14px; background: #2a1416;
  border: 1px solid #5a2326; border-radius: 8px; color: #ef8b8b;
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 13px;
  white-space: pre-wrap; }
.err b { color: #f3b0b0; }
/* Transcript as a chat thread — you're looking at the rep's messaging app, so
   the rep (agent) sits on the right and the customer on the left. */
.convo { display: flex; flex-direction: column; gap: 10px; padding: 16px 18px 18px; }
.msg { display: flex; flex-direction: column; max-width: 78%; }
.msg.rep { align-self: flex-end; align-items: flex-end; }
.msg.cust { align-self: flex-start; align-items: flex-start; }
.msg .who { font-size: 11px; text-transform: uppercase; letter-spacing: .06em;
  color: #9aa0a6; margin: 0 6px 3px; display: flex; gap: 8px; align-items: center; }
.msg .who a { color: inherit; text-decoration: none; }
.msg .who a:hover { text-decoration: underline; }
.bubble { white-space: pre-wrap; padding: 9px 13px; border-radius: 18px;
  word-wrap: break-word; }
.msg.rep .bubble { background: #262b36; color: #e6e6e6; border-bottom-right-radius: 5px; }
.msg.cust .bubble { background: #0b84ff; color: #fff; border-bottom-left-radius: 5px; }
"""


def _esc(x) -> str:
    return html.escape(str(x), quote=True)


def _trace_link(url: str | None, label: str) -> str:
    if not url:
        return ""
    return f' <a href="{_esc(url)}" target="_blank" rel="noopener">{_esc(label)} ↗</a>'


def _trial_block(t: dict) -> str:
    if t["passed"]:
        badge = '<span class="badge pass">PASS</span>'
    else:
        badge = '<span class="badge fail">FAIL</span>'
    comp = ("" if t["completed"]
            else '<span class="badge warn">incomplete</span>')
    errored = ('<span class="badge fail">errored</span>' if t.get("error") else "")

    checks = []
    for v in t["verdicts"]:
        mk = '<span class="mk ok">✓</span>' if v["passed"] else '<span class="mk no">✗</span>'
        tags = ""
        if v.get("stochastic"):
            tags += ' <span class="tag">stochastic</span>'
        if not v.get("required", True):
            tags += ' <span class="tag">advisory</span>'
        checks.append(
            f'<div class="check">{mk}<span class="nm">{_esc(v["name"])}</span>{tags}'
            f'<span class="dt">{_esc(v["detail"])}</span></div>'
        )

    turns = []
    for e in t["events"]:
        role = e["role"]
        side = "rep" if role == "rep" else "cust"
        link = _trace_link(e.get("trace_url"), "trace") if role == "rep" else ""
        turns.append(
            f'<div class="msg {side}">'
            f'<div class="who">{_esc("rep" if role == "rep" else "customer")}{link}</div>'
            f'<div class="bubble">{_esc(e["text"])}</div></div>'
        )

    session_link = ""
    if t.get("session_trace_url"):
        session_link = (
            f'<span class="right"><a href="{_esc(t["session_trace_url"])}" '
            f'target="_blank" rel="noopener">full session trace ↗</a></span>'
        )

    err_block = ""
    if t.get("error"):
        err_block = f'<div class="err"><b>agent raised:</b> {_esc(t["error"])}</div>'

    return (
        '<section class="trial"><header>'
        f'{badge}{comp}{errored}<h2>Trial {t["index"]}</h2>'
        f'<span class="right" style="color:#9aa0a6">{t["turns"]} msgs · '
        f'stop={_esc(t["stopped_reason"])}</span>{session_link}'
        '</header>'
        f'<div class="checks">{"".join(checks)}</div>'
        f'{err_block}'
        f'<div class="convo">{"".join(turns)}</div>'
        '</section>'
    )


def build_html(run: dict) -> str:
    passed, trials = run["passed_count"], run["trials"]
    n = len(trials)
    cls = "ok" if passed == n else "bad"
    body = "".join(_trial_block(t) for t in trials)
    meta = (
        f'<span class="meta">agent <code>{_esc(run["agent_spec"])}</code></span>'
        f'<span class="meta">sim <code>{_esc(run["sim_model"])}</code></span>'
        f'<span class="meta">judge <code>{_esc(run["judge_model"])}</code></span>'
    )
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>peico-bench · {_esc(run["task_id"])}</title>
<style>{_CSS}</style></head>
<body><div class="wrap">
<h1>{_esc(run["task_id"])}</h1>
<p class="sub">persona: {_esc(run["persona_name"])} · {_esc(run["generated_at"])}</p>
<div class="summary">
  <span class="score {cls}">pass^{n} = {passed}/{n}</span>
  {meta}
</div>
{body}
</div></body></html>"""


def write_report(path: Path, run: dict) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(build_html(run), encoding="utf-8")
    return path
