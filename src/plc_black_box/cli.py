from __future__ import annotations

import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .simulator import create_demo


class DashboardHandler(BaseHTTPRequestHandler):
    database = Path("black-box-demo.sqlite")
    web_root = Path.cwd() / "web"

    def do_GET(self) -> None:  # noqa: N802
        recorder, incident_id = create_demo(str(self.database))
        if self.path == "/api/incidents":
            body = json.dumps(recorder.incidents()).encode()
            content_type = "application/json"
        elif self.path.startswith("/api/incidents/"):
            requested = int(self.path.rsplit("/", 1)[-1] or incident_id)
            body = json.dumps(recorder.export(requested)).encode()
            content_type = "application/json"
        else:
            path = self.web_root / "index.html"
            if not path.exists():
                self.send_error(404, "run from the repository root")
                return
            body = path.read_bytes()
            content_type = "text/html; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        return


def main() -> None:
    parser = argparse.ArgumentParser(description="capture and replay PLC incidents")
    subparsers = parser.add_subparsers(dest="command", required=True)
    demo = subparsers.add_parser("demo")
    demo.add_argument("--database", default=":memory:")
    serve = subparsers.add_parser("serve")
    serve.add_argument("--port", type=int, default=8041)
    args = parser.parse_args()
    if args.command == "demo":
        recorder, incident_id = create_demo(args.database)
        print(json.dumps(recorder.export(incident_id), indent=2))
        return
    server = ThreadingHTTPServer(("127.0.0.1", args.port), DashboardHandler)
    print(f"plc black box: http://127.0.0.1:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()

