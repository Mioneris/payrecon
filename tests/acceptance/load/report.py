"""The report of a level and its verdict (D-0042), then the summary of the ladder.

Latency percentiles are over the answers the step expects (a payment refused for the balance included): a 503 is fast
and would flatter them, so 503s are counted apart, by code. ``retries`` — attempts beyond the first of an operation.
"""

import statistics
from collections import Counter
from dataclasses import dataclass

from load.runner import (
    ABANDONED,
    ENDPOINTS,
    INSUFFICIENT_FUNDS,
    OK,
    PAY,
    UNEXPECTED,
    Drain,
    Level,
    Operation,
    Recovery,
    Sample,
)

SERVER_ERROR = 500
UNAVAILABLE = 503
EXPECTED = frozenset({OK, INSUFFICIENT_FUNDS})


@dataclass(frozen=True, slots=True)
class Outcome:
    level: Level
    recovery: Recovery
    drain: Drain
    violations: list[str]
    generator_cpu: float  # cores the Go generator used over the burst


@dataclass(frozen=True, slots=True)
class Row:
    name: str
    attempts: int
    rps: float
    p50: float | None
    p95: float | None
    p99: float | None
    unexpected: int
    busy: int
    overloaded: int
    operator_unavailable: int
    retries: int
    abandoned: int


@dataclass(frozen=True, slots=True)
class Summary:
    users: int
    rps: float
    p95: float | None
    refused: int
    abandoned: int
    passed: bool


def _percentiles(values: list[float]) -> tuple[float | None, float | None, float | None]:
    if len(values) < 2:  # quantiles need two points
        only = values[0] if values else None
        return only, only, only
    cuts = statistics.quantiles(values, n=100, method="inclusive")
    return cuts[49], cuts[94], cuts[98]


def p95_of(samples: list[Sample]) -> float | None:
    return _percentiles([s.elapsed_ms for s in samples if s.outcome in EXPECTED])[1]


def _row(name: str, level: Level, *, endpoint: str | None = None, hot: bool | None = None) -> Row:
    def picked(item: Sample | Operation) -> bool:
        return (endpoint is None or item.endpoint == endpoint) and (hot is None or item.hot == hot)

    samples = [s for s in level.samples if picked(s)]
    operations = [o for o in level.operations if picked(o)]
    outcomes = Counter(s.outcome for s in samples)
    p50, p95, p99 = _percentiles([s.elapsed_ms for s in samples if s.outcome in EXPECTED])
    return Row(
        name=name,
        attempts=len(samples),
        rps=len(samples) / level.window_s if level.window_s > 0 else 0.0,
        p50=p50,
        p95=p95,
        p99=p99,
        unexpected=sum(n for outcome, n in outcomes.items() if outcome.startswith(UNEXPECTED)),
        busy=outcomes["busy"],
        overloaded=outcomes["overloaded"],
        operator_unavailable=outcomes["operator_unavailable"],
        retries=sum(o.attempts - 1 for o in operations),
        abandoned=sum(1 for o in operations if o.result == ABANDONED),
    )


def _ms(value: float | None) -> str:
    return "-" if value is None else f"{value:.0f}"


def abandoned_of(outcome: Outcome) -> Counter[str]:
    return Counter(o.endpoint for o in outcome.level.operations if o.result == ABANDONED)


def verdict(outcome: Outcome, p95_budget_ms: float | None, *, stress: bool) -> list[str]:
    """The reasons the level fails; empty — it passes.

    A stress level (past the capacity, D-0045) does not fail for operations the client abandoned after 30 s of 503:
    they go to the report with their cause. 5xx other than 503, money and the recovery are gated as on any level.
    """
    level = outcome.level
    reasons: list[str] = []
    unexpected = Counter(s.outcome for s in level.samples if s.outcome.startswith(UNEXPECTED))
    if unexpected:
        reasons.append(f"unexpected answers: {dict(unexpected)}")
    server_errors = Counter(
        s.status for s in level.samples if s.status is not None and s.status >= SERVER_ERROR and s.status != UNAVAILABLE
    )
    if server_errors:
        reasons.append(f"5xx other than 503: {dict(server_errors)}")
    abandoned = abandoned_of(outcome)
    if abandoned and not stress:
        reasons.append(f"operations abandoned after 30 s of 503: {dict(abandoned)}")
    drain = outcome.drain
    if drain.not_credited:
        reasons.append(f"paid by card, not credited: {len(drain.not_credited)} {drain.not_credited[:5]}")
    if outcome.violations:
        reasons.append(f"invariants broken: {len(outcome.violations)}")
    reasons.extend(f"not recovered: {problem}" for problem in outcome.recovery.problems)
    p95 = p95_of(level.samples)
    if p95 is None:
        reasons.append("no answered operations")
    elif p95_budget_ms is not None and p95 > p95_budget_ms:
        reasons.append(f"p95 {p95:.0f} ms > {p95_budget_ms:.0f} ms")
    return reasons


def render_level(
    outcome: Outcome, p95_budget_ms: float | None, header: list[str], *, stress: bool
) -> tuple[str, Summary]:
    """The level's report text and its line of the summary."""
    level = outcome.level
    rows = [_row(name, level, endpoint=name) for name in ENDPOINTS]
    rows.append(_row("TOTAL", level))
    rows.append(_row("hot account (all)", level, hot=True))
    lines = [
        *header,
        f"generator (Go, D-0044): {outcome.generator_cpu:.2f} cores of CPU over the burst",
        f"measured window: {level.window_s:.1f} s",
        "",
    ]
    lines.append(
        f"{'endpoint':<30}{'attempts':>9}{'rps':>7}{'p50':>7}{'p95':>7}{'p99':>7}"
        f"{'unexp':>7}{'busy':>6}{'overl':>7}{'op_un':>7}{'retry':>7}{'aband':>7}"
    )
    lines.extend(
        f"{r.name:<30}{r.attempts:>9}{r.rps:>7.1f}{_ms(r.p50):>7}{_ms(r.p95):>7}{_ms(r.p99):>7}"
        f"{r.unexpected:>7}{r.busy:>6}{r.overloaded:>7}{r.operator_unavailable:>7}{r.retries:>7}{r.abandoned:>7}"
        for r in rows
    )
    payments = Counter(s.outcome for s in level.samples if s.endpoint == PAY and s.outcome in EXPECTED)
    lines.append("")
    lines.append(
        f"payments: paid {payments[OK]}, refused insufficient_funds {payments[INSUFFICIENT_FUNDS]} "
        "(the top-up's webhook had not come yet)"
    )
    recovery = outcome.recovery
    probes = ", ".join(f"{ms:.0f}" for ms in recovery.probes_ms)
    lines.append(f"recovery right after the burst: GET /ready {recovery.ready_status}; GET /account ms: {probes}")
    drain = outcome.drain
    lines.append(
        f"drain ({drain.seconds:.0f} s): paid by card {drain.confirmed}; credited by webhook {drain.by_webhook}, "
        f"by reconciliation {drain.by_reconciliation}; not credited {len(drain.not_credited)}"
    )
    lines.append(
        f"invariants I1/I2/I3 over {len(level.customers)} customers: "
        + ("hold" if not outcome.violations else f"{len(outcome.violations)} broken")
    )
    lines.extend(f"  - {violation}" for violation in outcome.violations[:20])
    reasons = verdict(outcome, p95_budget_ms, stress=stress)
    budget = f"p95 <= {p95_budget_ms:.0f} ms" if p95_budget_ms is not None else "p95 reported, not gated"
    if stress:
        abandoned = abandoned_of(outcome)
        lines.append(
            f"abandoned after 30 s of 503 (reported, not gated on a stress level, D-0045): {dict(abandoned) or 0} — "
            "past the capacity; the operator's feed takes one writer at a time (D-0017), ~19 confirms a second"
        )
        lines.append(
            "gate (stress level, D-0045): 0 unexpected, 0 5xx other than 503, every paid top-up credited, I1-I3, "
            "recovered; " + budget
        )
    else:
        lines.append(
            "gate: 0 unexpected, 0 5xx other than 503, 0 abandoned, every paid top-up credited, I1-I3, recovered, "
            + budget
        )
    lines.append("verdict: PASS" if not reasons else "verdict: FAIL")
    lines.extend(f"  - {reason}" for reason in reasons)
    total = rows[len(ENDPOINTS)]
    summary = Summary(
        users=level.users,
        rps=total.rps,
        p95=total.p95,
        refused=total.busy + total.overloaded + total.operator_unavailable,
        abandoned=total.abandoned,
        passed=not reasons,
    )
    return "\n".join(lines) + "\n", summary


def render_summary(summaries: list[Summary]) -> str:
    lines = ["== ladder", f"{'users':>6}{'rps':>8}{'p95 ms':>9}{'503':>7}{'abandoned':>11}  verdict"]
    lines.extend(
        f"{s.users:>6}{s.rps:>8.1f}{_ms(s.p95):>9}{s.refused:>7}{s.abandoned:>11}  {'PASS' if s.passed else 'FAIL'}"
        for s in summaries
    )
    passed = all(s.passed for s in summaries)
    lines.append(f"load: {'PASS' if passed else 'FAIL'}")
    return "\n".join(lines) + "\n"
