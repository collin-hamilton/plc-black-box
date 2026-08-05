from __future__ import annotations

from .recorder import Recorder, TriggerRule


def create_demo(path: str = ":memory:") -> tuple[Recorder, int]:
    recorder = Recorder(
        path,
        pre_seconds=5,
        post_seconds=5,
        rules=[TriggerRule("Conveyor.Faulted", True, "conveyor jam")],
    )
    incident_id = 0
    for second in range(18):
        jammed = 8 <= second < 12
        created = recorder.record(
            float(second),
            {
                "Conveyor.Running": not jammed,
                "Conveyor.Faulted": jammed,
                "Conveyor.SpeedFpm": 0.0 if jammed else 42.0,
                "Photoeye.Blocked": jammed,
            },
        )
        if created:
            incident_id = created[0]
    recorder.finalize(20)
    return recorder, incident_id

