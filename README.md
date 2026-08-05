# plc black box

plc black box is a read-only incident recorder for intermittent machine faults. it keeps a rolling tag buffer, freezes the events before and after a trigger, and exports a deterministic bundle that can be inspected or replayed without reconnecting to the machine.

the default demo simulates a conveyor jam. no plc hardware or vendor sdk is required to run it.

## features

- records timestamped scalar, boolean, string, array or structured tag values.
- triggers only on a transition into the configured fault state.
- preserves a configurable pre-trigger and post-trigger window.
- stores captures in sqlite with no external database service.
- protects incident evidence while pruning unreferenced rolling-buffer data.
- exports a versioned json incident bundle.
- replays snapshots into a caller-supplied simulator callback.
- includes a local incident timeline dashboard.
- does not contain a plc write method.

## quick start

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install -e .
plc-black-box demo
plc-black-box serve
```

open `http://127.0.0.1:8041` to inspect the generated conveyor incident.

## integration boundary

`Recorder.record(timestamp, values)` accepts one consistent snapshot from any poller. an Allen-Bradley, Beckhoff, Modbus or OPC UA adapter only needs to return a mapping of tag names to values. vendor communication is intentionally outside the evidence store so the recorder remains testable and read-only.

replay also accepts a callback instead of a live controller connection. this makes it possible to drive a software model, unit test or hardware-in-the-loop simulator without accidentally writing recorded values back to production equipment.

## running tests

```sh
python -m unittest discover -s tests -v
```

the tests verify pre/post window boundaries, transition-only triggering and deterministic snapshot replay.

## important limitation

the host clock and plc scan are not automatically synchronized. high-speed sequence analysis requires a controller timestamp, a known poll interval or a hardware capture system with an appropriate timing guarantee. this tool is diagnostic evidence, not a safety recorder.

