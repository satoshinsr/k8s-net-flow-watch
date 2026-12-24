"""Build the report and render it as Markdown."""

from __future__ import annotations

from datetime import datetime, timezone

from .sanitise import Sanitiser


def result(area: str, name: str, ok: bool, detail: str) -> dict:
    return {"area": area, "name": name, "status": "ok" if ok else "anomaly", "detail": detail}


def build(results: list[dict], now: datetime | None = None) -> dict:
    sanitiser = Sanitiser()
    now = now or datetime.now(timezone.utc)
    return {
        "generated": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "summary": {status: sum(r["status"] == status for r in results) for status in ("ok", "anomaly")},
        "results": [{**r, "name": sanitiser.text(r["name"]), "detail": sanitiser.text(r["detail"])} for r in results],
    }


def cell(value: str) -> str:
    return value.replace("\\", "\\\\").replace("|", "\\|").replace("<", "&lt;").replace("\n", " ")


def markdown(report: dict) -> str:
    summary = report["summary"]
    count = summary["anomaly"]
    lines = [
        "# Network flow watch", "",
        f"Generated {report['generated']}. {summary['ok']} ok, {count} {'anomaly' if count == 1 else 'anomalies'}.", "",
        "| Status | Area | Name | Detail |",
        "| --- | --- | --- | --- |",
    ]
    lines += ["| " + " | ".join(cell(r[k]) for k in ("status", "area", "name", "detail")) + " |" for r in report["results"]]
    return "\n".join(lines) + "\n"
