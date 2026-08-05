import unittest

from plc_black_box.recorder import Recorder, TriggerRule, replay


class RecorderTests(unittest.TestCase):
    def test_incident_contains_pre_trigger_and_post_trigger_events(self) -> None:
        recorder = Recorder(
            pre_seconds=2,
            post_seconds=2,
            rules=[TriggerRule("Fault", True, "test fault")],
        )
        incident_id = 0
        for timestamp in range(7):
            created = recorder.record(timestamp, {"Fault": timestamp == 3, "Value": timestamp})
            if created:
                incident_id = created[0]
        recorder.finalize(7)
        bundle = recorder.export(incident_id)
        times = {event["captured_at"] for event in bundle["events"]}
        self.assertEqual({1.0, 2.0, 3.0, 4.0, 5.0}, times)
        phases = {event["phase"] for event in bundle["events"]}
        self.assertEqual({"pre", "trigger", "post"}, phases)

    def test_trigger_only_fires_on_transition(self) -> None:
        recorder = Recorder(rules=[TriggerRule("Fault", True)])
        recorder.record(1, {"Fault": False})
        first = recorder.record(2, {"Fault": True})
        second = recorder.record(3, {"Fault": True})
        self.assertEqual(1, len(first))
        self.assertEqual([], second)

    def test_replay_preserves_snapshots(self) -> None:
        recorder = Recorder(pre_seconds=1, post_seconds=1, rules=[TriggerRule("Fault", True)])
        recorder.record(1, {"Fault": False, "Count": 1})
        incident_id = recorder.record(2, {"Fault": True, "Count": 2})[0]
        recorder.record(3, {"Fault": False, "Count": 3})
        received = []
        replay(recorder.export(incident_id), lambda timestamp, values: received.append((timestamp, dict(values))))
        self.assertEqual([1.0, 2.0, 3.0], [item[0] for item in received])
        self.assertEqual(2, received[1][1]["Count"])


if __name__ == "__main__":
    unittest.main()

