"""The report of a load run: a table per endpoint, the totals and a verdict against the thresholds.

Latency percentiles are over the answers with the expected status: a refused 503 is fast and would flatter them, so
503s are counted apart, by code.
"""

import statistics
from collections import Counter
from dataclasses import dataclass

from load.runner import OK, Sample

SERVER_ERROR = 500
UNAVAILABLE = 503


@dataclass(frozen=True, slots=True)
class Thresholds:
    p95_ms: float
    max_503_share: float


@dataclass(frozen=True, slots=True)
class Row:
    name: str
    count: int
    rps: float
    p50: float | None
    p95: float | None
    p99: float | None
    unexpected: int
    busy: int
    overloaded: int


def _percentiles(values: list[float]) -> tuple[float | None, float | None, float | None]:
    if len(values) < 2:  # quantiles need two points
        only = values[0] if values else None
        return only, only, only
    cuts = statistics.quantiles(values, n=100, method="inclusive")
    return cuts[49], cuts[94], cuts[98]


def _row(name: str, samples: list[Sample], window_s: float) -> Row:
    outcomes = Counter(sample.outcome for sample in samples)
    p50, p95, p99 = _percentiles([sample.elapsed_ms for sample in samples if sample.outcome == OK])
    return Row(
        name=name,
        count=len(samples),
        rps=len(samples) / window_s if window_s > 0 else 0.0,
        p50=p50,
        p95=p95,
        p99=p99,
        unexpected=sum(n for outcome, n in outcomes.items() if outcome.startswith("unexpected")),
        busy=outcomes["busy"],
        overloaded=outcomes["overloaded"],
    )


def _ms(value: float | None) -> str:
    return "-" if value is None else f"{value:.1f}"


def verdict(samples: list[Sample], thresholds: Thresholds) -> list[str]:
    """The reasons the run fails; empty — it passes."""
    reasons: list[str] = []
    unexpected = Counter(sample.outcome for sample in samples if sample.outcome.startswith("unexpected"))
    if unexpected:
        reasons.append(f"unexpected answers: {dict(unexpected)}")
    server_errors = [
        s for s in samples if s.status is not None and s.status >= SERVER_ERROR and s.status != UNAVAILABLE
    ]
    if server_errors:
        reasons.append(f"5xx other than 503: {len(server_errors)}")
    unavailable = sum(1 for sample in samples if sample.status == UNAVAILABLE)
    share = unavailable / len(samples) if samples else 0.0
    if share > thresholds.max_503_share:
        reasons.append(f"503 share {share:.2%} > {thresholds.max_503_share:.2%}")
    _, p95, _ = _percentiles([sample.elapsed_ms for sample in samples if sample.outcome == OK])
    if p95 is None:
        reasons.append("no successful answers")
    elif p95 > thresholds.p95_ms:
        reasons.append(f"p95 {p95:.1f} ms > {thresholds.p95_ms:.0f} ms")
    return reasons


def render(samples: list[Sample], window_s: float, header: list[str], thresholds: Thresholds) -> tuple[str, bool]:
    """The report text and whether the run passed."""
    names = sorted({sample.endpoint for sample in samples})
    rows = [_row(name, [s for s in samples if s.endpoint == name], window_s) for name in names]
    rows.append(_row("TOTAL", samples, window_s))
    lines = [*header, f"measured window: {window_s:.1f} s", ""]
    lines.append(
        f"{'endpoint':<18}{'count':>8}{'rps':>9}{'p50 ms':>9}{'p95 ms':>9}{'p99 ms':>9}"
        f"{'unexpected':>12}{'busy':>7}{'overloaded':>12}"
    )
    lines.extend(
        f"{row.name:<18}{row.count:>8}{row.rps:>9.1f}{_ms(row.p50):>9}{_ms(row.p95):>9}{_ms(row.p99):>9}"
        f"{row.unexpected:>12}{row.busy:>7}{row.overloaded:>12}"
        for row in rows
    )
    reasons = verdict(samples, thresholds)
    lines.append("")
    lines.append(
        f"thresholds: 0 unexpected, 0 5xx other than 503, 503 share <= {thresholds.max_503_share:.2%}, "
        f"p95 <= {thresholds.p95_ms:.0f} ms"
    )
    lines.append("verdict: PASS" if not reasons else "verdict: FAIL")
    lines.extend(f"  - {reason}" for reason in reasons)
    return "\n".join(lines) + "\n", not reasons
