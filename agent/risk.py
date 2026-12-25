"""Score rule hits, dedupe them into incidents and optionally merge overlapping ones."""

from dataclasses import replace
from datetime import timedelta

from agent.models import Alert
from agent.rules import Hit

WORST_FIRST = ("critical", "high", "medium", "low")


def score(hit: Hit, config: dict) -> tuple[float, str, str]:
    """weight x night x novelty x zone, returned with its severity band and the working."""
    total = float(config["weights"][hit.base_severity])
    facts = [f"{hit.base_severity} base {total:.0f}"]
    night = config["night"]
    factors = []
    if hit.ts.hour >= night["start_hour"] or hit.ts.hour < night["end_hour"]:
        factors.append((night["factor"], f"night ({hit.ts:%H:%M})"))
    if hit.entity_id:  # drone safety rules have no entity: no novelty or zone factor
        kind = "known" if hit.known else "new"
        factors.append((config["novelty"][kind], "known or seen earlier today" if hit.known else "new today"))
        factors.append((config["zone_sensitivity"].get(hit.zone, 1.0), f"{hit.zone} sensitivity"))
    for factor, why in factors:
        if factor != 1.0:
            total *= factor
            facts.append(f"x{factor} {why}")
    severity = next((name for name, floor in config["bands"].items() if total >= floor), "low")
    reasoning = f"{hit.rule}: " + " ".join(facts) + f" = {total:.0f} ({severity})"
    return round(total, 1), severity, "; ".join([reasoning, *hit.notes])


class AlertBook:
    """One incident per (rule, entity) while hits keep arriving within the dedupe window."""

    def __init__(self, config: dict) -> None:
        self.config = config
        self.window = timedelta(minutes=config["dedupe_minutes"])
        self.alerts: list[Alert] = []
        self._open: dict[tuple[str, str | None], tuple[Alert, float]] = {}

    def add(self, hit: Hit) -> Alert:
        """Returns the incident that was opened or updated."""
        points, severity, reasoning = score(hit, self.config)
        key = (hit.rule, hit.entity_id)
        alert, magnitude = self._open.get(key, (None, 0.0))
        if alert is None or (hit.since or hit.ts) - alert.ts_end > self.window:
            alert = Alert(
                f"A{len(self.alerts) + 1:03d}", hit.rule, severity, points, hit.message,
                hit.since or hit.ts, hit.ts, list(hit.frame_ids), hit.zone,
                hit.recommendation, reasoning, hit.entity_id,
            )
            self.alerts.append(alert)
        else:
            if points > alert.score:
                alert.score, alert.severity, alert.reasoning = points, severity, reasoning
                alert.message, alert.zone, alert.recommendation = hit.message, hit.zone, hit.recommendation
            elif hit.magnitude > magnitude:
                alert.message = hit.message
            alert.ts_end = hit.ts
            alert.frame_ids += [f for f in hit.frame_ids if f not in alert.frame_ids]
        self._open[key] = (alert, max(magnitude, hit.magnitude))
        return alert


def merge_incidents(alerts: list[Alert], window: timedelta) -> list[Alert]:
    """One alert per entity for incidents within ``window`` of each other; the highest score leads."""
    groups: list[list[Alert]] = []
    for alert in sorted(alerts, key=lambda a: a.ts_start):
        group = next(
            (g for g in groups
             if alert.entity_id and g[0].entity_id == alert.entity_id
             and alert.ts_start - max(a.ts_end for a in g) <= window),
            None,
        )
        if group:
            group.append(alert)
        else:
            groups.append([alert])

    merged = []
    for group in groups:
        lead = max(group, key=lambda a: (a.score, -WORST_FIRST.index(a.severity)))
        others = [a.rule for a in group if a is not lead]
        merged.append(replace(
            lead,
            ts_start=min(a.ts_start for a in group),
            ts_end=max(a.ts_end for a in group),
            frame_ids=sorted({f for a in group for f in a.frame_ids}),
            reasoning=lead.reasoning + (f"; merged with {', '.join(others)}" if others else ""),
        ))
    return merged
