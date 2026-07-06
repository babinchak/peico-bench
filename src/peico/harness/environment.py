"""The environment service: what an agent is given access to for one session.

This is the *only* surface an agent touches. It never holds the database; it
issues calls against this handle, which the bench scopes to one session's world:

    query(sql)          read-only SQL over the session world
    write(sql)          mutate the session world; returns the resulting changeset
    rate(facts, as_of)  the canonical physics (the bench's rating engine)
    rate_policy(id)     price an EXISTING policy from its current DB facts
    search_kb(q)        convenience search over the kb_documents wiki

Raw SQL is allowed on both reads and writes (design principle 9): rule enforcement
lives in the expected outcome, not the write path. Every call returns a plain
JSON-serializable dict — successes and structured errors alike — so the agent can
read an error and recover. Errors are never raised across this boundary.

The handle also carries the bench-minted ``session_id`` — the correlation key the
agent can stamp onto its own telemetry (e.g. a trace id) so the bench's report can
deep-link each session/turn to whatever tracing backend the agent uses, without
the bench knowing anything about that backend.

Transport-agnostic by construction: locally the agent calls these methods
directly (object injection); the same shapes go over HTTP later (doc 08).
"""
from __future__ import annotations

import re

from peico import rating

from . import changeset as cs

_MAX_ROWS = 200

# query is read-only: SELECT/WITH only, single statement.
_READ_OK = re.compile(r"^\s*(select|with)\b", re.IGNORECASE)
_READ_FORBIDDEN = re.compile(
    r"\b(insert|update|delete|drop|alter|create|replace|attach|detach|pragma|vacuum|reindex)\b",
    re.IGNORECASE,
)
# write forbids only cross-database / pragma escapes; INSERT/UPDATE/DELETE/DDL are
# all fair game — landing the wrong rows just fails the changeset.
_WRITE_FORBIDDEN = re.compile(r"\b(attach|detach|pragma)\b", re.IGNORECASE)


def _one_statement(sql: str) -> str | None:
    """The lone SQL statement in ``sql`` (trailing semicolon stripped), or None
    if it contains several. Semicolons inside quoted strings/identifiers are
    data, not separators — free-text values (a suitability stated_need, a note)
    legitimately contain them, and rejecting those writes fails honest agents."""
    text = sql.strip()
    quote = None
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if quote:
            if ch == quote:
                if i + 1 < n and text[i + 1] == quote:  # doubled-quote escape
                    i += 1
                else:
                    quote = None
        elif ch in ("'", '"'):
            quote = ch
        elif ch == ";" and text[i + 1 :].strip(" \t\r\n;"):
            return None  # real separator: another statement follows
        i += 1
    return text.rstrip(";").rstrip()


class Environment:
    """A session-scoped handle over one :class:`World`."""

    def __init__(self, world, *, session_id: str | None = None,
                 capabilities: tuple[str, ...] = ("query", "write", "rate", "rate_policy", "search_kb")):
        self.world = world
        self.session_id = session_id
        self.capabilities = list(capabilities)

    @property
    def anchor_date(self) -> str:
        return self.world.anchor_date

    # -- reads ----------------------------------------------------------------

    def query(self, sql: str) -> dict:
        """Run a read-only SQL query; return rows or a structured error."""
        stmt = _one_statement(sql)
        if stmt is None:
            return {"error": "one_statement_only"}
        if not _READ_OK.match(stmt) or _READ_FORBIDDEN.search(stmt):
            return {"error": "read_only", "detail": "Only SELECT/WITH queries are allowed."}
        con = self.world.connect(writable=False)
        try:
            rows = [dict(r) for r in con.execute(stmt).fetchmany(_MAX_ROWS + 1)]
        except Exception as exc:  # noqa: BLE001 — SQL errors are feedback for the agent
            return {"error": "sql_error", "detail": str(exc)}
        finally:
            con.close()
        truncated = len(rows) > _MAX_ROWS
        return {
            "rows": rows[:_MAX_ROWS],
            "row_count": min(len(rows), _MAX_ROWS),
            "truncated": truncated,
        }

    def search_kb(self, query: str, limit: int = 8) -> dict:
        """Keyword search over the policy wiki (kb_documents)."""
        terms = [t for t in re.split(r"\s+", query.strip().lower()) if t]
        if not terms:
            return {"results": []}
        con = self.world.connect(writable=False)
        try:
            docs = con.execute(
                "SELECT doc_id, title, category, applies_to, body_md FROM kb_documents"
            ).fetchall()
        except Exception as exc:  # noqa: BLE001
            return {"error": "sql_error", "detail": str(exc)}
        finally:
            con.close()
        scored = []
        for d in docs:
            body = d["body_md"] or ""
            hay = f"{d['title']} {d['category']} {body}".lower()
            score = sum(hay.count(t) for t in terms)
            if score:
                scored.append((score, d, body))
        scored.sort(key=lambda x: x[0], reverse=True)
        results = [
            {
                "doc_id": d["doc_id"],
                "title": d["title"],
                "category": d["category"],
                "applies_to": d["applies_to"],
                "snippet": (body[:240] + "…") if len(body) > 240 else body,
            }
            for _, d, body in scored[: max(1, limit)]
        ]
        return {"results": results}

    # -- physics --------------------------------------------------------------

    def rate(self, facts: dict, as_of: str | None = None) -> dict:
        """Price a policy via the bench's canonical rating engine."""
        when = as_of or self.world.anchor_date
        try:
            result = rating.price(facts, when, self.world.rating_context())
        except Exception as exc:  # noqa: BLE001 — missing/invalid facts are feedback
            return {"error": "rate_failed", "detail": str(exc)}
        return {"as_of": when, **result}

    def rate_policy(self, policy_id: str, as_of: str | None = None) -> dict:
        """Price an EXISTING policy from its current DB facts.

        Assembles the facts through the same code path the generator and the
        instance validator use (single source of truth), so on an untouched
        policy this reproduces the stored premium exactly, and after the agent
        mutates coverages/tier/billing it yields the canonical new price. The
        result is physics feedback only — persisting it is the agent's job.

        Defaults ``as_of`` to the policy's own ``rating_as_of`` (comparable to
        the stored premium across rate-table versions); pass an explicit date
        to price a different effective date.
        """
        from peico.generate import assemble_facts

        con = self.world.connect(writable=False)
        try:
            pol = con.execute(
                "SELECT rating_as_of FROM policies WHERE policy_id=?", (policy_id,)
            ).fetchone()
            if pol is None:
                return {"error": "not_found", "policy_id": policy_id}
            when = as_of or pol["rating_as_of"] or self.world.anchor_date
            ctx = self.world.rating_context()
            payloads = {k: rows[0]["payload"] for k, rows in ctx.rate_tables.items()}
            facts = assemble_facts(con, policy_id, payloads)
            result = rating.price(facts, when, ctx)
        except Exception as exc:  # noqa: BLE001 — unpriceable state is feedback
            return {"error": "rate_failed", "detail": str(exc)}
        finally:
            con.close()
        return {"as_of": when, "facts": facts, **result}

    # -- writes ---------------------------------------------------------------

    def write(self, sql: str) -> dict:
        """Mutate the session world; return the changeset this write produced.

        The changeset (this write's before→after diff) is feedback for the agent —
        independent of final grading, which diffs the whole session seed→final.
        """
        if not self.world.writable:
            return {"error": "read_only_world"}
        stmt = _one_statement(sql)
        if stmt is None:
            return {"error": "one_statement_only"}
        if _WRITE_FORBIDDEN.search(stmt):
            return {"error": "forbidden", "detail": "attach/detach/pragma are not allowed."}
        con = self.world.connect(writable=True)
        try:
            before = cs.snapshot(con)
            cur = con.execute(stmt)
            rowcount = cur.rowcount
            con.commit()
            after = cs.snapshot(con)
        except Exception as exc:  # noqa: BLE001 — SQL errors are feedback
            con.rollback()
            return {"error": "sql_error", "detail": str(exc)}
        finally:
            con.close()
        return {"ok": True, "rows_affected": rowcount, "changeset": cs.diff(before, after)}
