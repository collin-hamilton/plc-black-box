from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable, Iterator, Mapping


@dataclass(frozen=True)
class TriggerRule:
    tag: str
    equals: object
    name: str = "fault"

    def matches(self, value: object) -> bool:
        return value == self.equals


class Recorder:
    def __init__(
        self,
        path: str | Path = ":memory:",
        *,
        pre_seconds: float = 30.0,
        post_seconds: float = 60.0,
        retention_seconds: float = 3600.0,
        max_buffer_events: int = 100_000,
        rules: Iterable[TriggerRule] = (),
    ) -> None:
        self.pre_seconds = pre_seconds
        self.post_seconds = post_seconds
        self.retention_seconds = retention_seconds
        self.max_buffer_events = max_buffer_events
        self.rules = list(rules)
        self.previous: dict[str, object] = {}
        self.connection = sqlite3.connect(str(path))
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA foreign_keys = ON")
        self._create_schema()

    def _create_schema(self) -> None:
        self.connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY,
                captured_at REAL NOT NULL,
                tag TEXT NOT NULL,
                value_json TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_events_time ON events(captured_at);
            CREATE TABLE IF NOT EXISTS incidents (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                trigger_at REAL NOT NULL,
                trigger_tag TEXT NOT NULL,
                trigger_value_json TEXT NOT NULL,
                capture_until REAL NOT NULL,
                status TEXT NOT NULL DEFAULT 'capturing'
            );
            CREATE TABLE IF NOT EXISTS incident_events (
                incident_id INTEGER NOT NULL REFERENCES incidents(id) ON DELETE CASCADE,
                event_id INTEGER NOT NULL REFERENCES events(id) ON DELETE RESTRICT,
                phase TEXT NOT NULL,
                PRIMARY KEY (incident_id, event_id)
            );
            """
        )

    def record(self, captured_at: float, values: Mapping[str, object]) -> list[int]:
        if not values:
            return []
        if any(not tag or not isinstance(tag, str) for tag in values):
            raise ValueError("every tag must be a non-empty string")
        event_ids: list[int] = []
        with self.connection:
            for tag, value in sorted(values.items()):
                cursor = self.connection.execute(
                    "INSERT INTO events(captured_at, tag, value_json) VALUES (?, ?, ?)",
                    (captured_at, tag, json.dumps(value, separators=(",", ":"))),
                )
                event_ids.append(int(cursor.lastrowid))

            active = self.connection.execute(
                "SELECT id, trigger_at, capture_until FROM incidents WHERE status = 'capturing'"
            ).fetchall()
            for incident in active:
                if captured_at <= incident["capture_until"]:
                    phase = "trigger" if captured_at == incident["trigger_at"] else "post"
                    self.connection.executemany(
                        "INSERT OR IGNORE INTO incident_events(incident_id, event_id, phase) VALUES (?, ?, ?)",
                        [(incident["id"], event_id, phase) for event_id in event_ids],
                    )
                else:
                    self.connection.execute(
                        "UPDATE incidents SET status = 'complete' WHERE id = ?", (incident["id"],)
                    )

            created: list[int] = []
            for rule in self.rules:
                if rule.tag not in values:
                    continue
                current = values[rule.tag]
                was_matching = rule.matches(self.previous.get(rule.tag))
                if rule.matches(current) and not was_matching:
                    cursor = self.connection.execute(
                        """INSERT INTO incidents(name, trigger_at, trigger_tag, trigger_value_json, capture_until)
                           VALUES (?, ?, ?, ?, ?)""",
                        (rule.name, captured_at, rule.tag, json.dumps(current), captured_at + self.post_seconds),
                    )
                    incident_id = int(cursor.lastrowid)
                    created.append(incident_id)
                    pre_events = self.connection.execute(
                        "SELECT id, captured_at FROM events WHERE captured_at >= ? AND captured_at <= ? ORDER BY id",
                        (captured_at - self.pre_seconds, captured_at),
                    ).fetchall()
                    self.connection.executemany(
                        "INSERT OR IGNORE INTO incident_events(incident_id, event_id, phase) VALUES (?, ?, ?)",
                        [
                            (
                                incident_id,
                                event["id"],
                                "trigger" if event["captured_at"] == captured_at else "pre",
                            )
                            for event in pre_events
                        ],
                    )
            self.previous.update(values)
            self._prune(captured_at)
        return created

    def _prune(self, now: float) -> None:
        self.connection.execute(
            """DELETE FROM events
               WHERE captured_at < ?
                 AND id NOT IN (SELECT event_id FROM incident_events)""",
            (now - self.retention_seconds,),
        )
        count = self.connection.execute("SELECT COUNT(*) FROM events").fetchone()[0]
        excess = count - self.max_buffer_events
        if excess > 0:
            self.connection.execute(
                """DELETE FROM events WHERE id IN (
                       SELECT id FROM events
                       WHERE id NOT IN (SELECT event_id FROM incident_events)
                       ORDER BY id LIMIT ?
                   )""",
                (excess,),
            )

    def finalize(self, now: float) -> None:
        with self.connection:
            self.connection.execute(
                "UPDATE incidents SET status = 'complete' WHERE capture_until < ?", (now,)
            )

    def incidents(self) -> list[dict[str, object]]:
        rows = self.connection.execute(
            """SELECT i.*, COUNT(ie.event_id) AS event_count
               FROM incidents i LEFT JOIN incident_events ie ON ie.incident_id = i.id
               GROUP BY i.id ORDER BY i.trigger_at DESC"""
        ).fetchall()
        return [dict(row) for row in rows]

    def export(self, incident_id: int) -> dict[str, object]:
        incident = self.connection.execute(
            "SELECT * FROM incidents WHERE id = ?", (incident_id,)
        ).fetchone()
        if incident is None:
            raise KeyError(f"incident {incident_id} does not exist")
        events = self.connection.execute(
            """SELECT e.captured_at, e.tag, e.value_json, ie.phase
               FROM incident_events ie JOIN events e ON e.id = ie.event_id
               WHERE ie.incident_id = ? ORDER BY e.captured_at, e.id""",
            (incident_id,),
        ).fetchall()
        return {
            "schema": "plc-black-box/incident-v1",
            "incident": dict(incident),
            "events": [
                {
                    "captured_at": row["captured_at"],
                    "tag": row["tag"],
                    "value": json.loads(row["value_json"]),
                    "phase": row["phase"],
                }
                for row in events
            ],
        }


def snapshots(bundle: Mapping[str, object]) -> Iterator[tuple[float, dict[str, object]]]:
    grouped: dict[float, dict[str, object]] = {}
    for event in bundle.get("events", []):  # type: ignore[union-attr]
        grouped.setdefault(float(event["captured_at"]), {})[str(event["tag"])] = event["value"]
    for captured_at in sorted(grouped):
        yield captured_at, grouped[captured_at]


def replay(bundle: Mapping[str, object], consumer: Callable[[float, Mapping[str, object]], None]) -> None:
    """Replay into a caller-supplied simulator. This function never writes to a PLC."""
    for captured_at, values in snapshots(bundle):
        consumer(captured_at, values)

