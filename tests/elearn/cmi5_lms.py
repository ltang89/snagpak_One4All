"""Tiny local cmi5 LMS + LRS used by browser tests."""

from __future__ import annotations

import json
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse


class Cmi5Store:
    def __init__(self) -> None:
        self.statements: list[dict] = []
        self.states: dict[tuple, object] = {}
        self.fetch_used = False
        self.token = "dGVzdC10b2tlbg=="
        self.registration = "760e3480-ba55-4991-94b0-01820dbd23a2"
        self.activity_id = "https://lms.example.test/activity/acme-orders"
        self.publisher_id = "https://one4all.local/courses/acme-orders-demo/au/main"
        self.session_id = "session-acme-orders-1"
        self.move_on = "CompletedAndPassed"
        self.mastery_score = 0.8
        self.auth_headers: list[tuple[str, str, str]] = []
        self.actor = {
            "objectType": "Agent",
            "name": "Practice Learner",
            "account": {"homePage": "https://lms.example.test", "name": "learner-1"},
        }

    def launch_data(self) -> dict:
        return {
            "contextTemplate": {
                "contextActivities": {
                    "grouping": [{"objectType": "Activity", "id": self.publisher_id}]
                },
                "extensions": {
                    "https://w3id.org/xapi/cmi5/context/extensions/sessionid": self.session_id,
                    "https://w3id.org/xapi/cmi5/context/extensions/publisherid": self.publisher_id,
                },
            },
            "launchMode": "Normal",
            "moveOn": self.move_on,
            **({"masteryScore": self.mastery_score} if self.mastery_score is not None else {}),
        }


def make_handler(root: Path, store: Cmi5Store):
    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(root), **kwargs)

        def log_message(self, format, *args):  # noqa: A003
            return

        def _json(self, code: int, payload) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(body)

        def do_OPTIONS(self):  # noqa: N802
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Headers", "*")
            self.send_header("Access-Control-Allow-Methods", "GET,POST,PUT,OPTIONS")
            self.end_headers()

        def do_POST(self):  # noqa: N802
            parsed = urlparse(self.path)
            if parsed.path == "/fetch":
                length = int(self.headers.get("Content-Length") or 0)
                if length:
                    self.rfile.read(length)
                if store.fetch_used:
                    self._json(200, {"error-code": "1", "error-text": "already used"})
                    return
                store.fetch_used = True
                self._json(200, {"auth-token": store.token})
                return
            if parsed.path.rstrip("/") == "/xapi/statements":
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length)
                payload = json.loads(raw.decode("utf-8"))
                if isinstance(payload, list):
                    store.statements.extend(payload)
                else:
                    store.statements.append(payload)
                self._json(200, [payload.get("id", "ok")] if isinstance(payload, dict) else ["ok"])
                return
            self.send_error(404)

        def do_GET(self):  # noqa: N802
            parsed = urlparse(self.path)
            store.auth_headers.append(("GET", self.path, self.headers.get("Authorization") or ""))
            if parsed.path.rstrip("/") == "/xapi/activities/state":
                query = parse_qs(parsed.query)
                state_id = query.get("stateId", [""])[0]
                if state_id == "LMS.LaunchData":
                    self._json(200, store.launch_data())
                    return
                key = (state_id, query.get("activityId", [""])[0], query.get("registration", [""])[0])
                if key in store.states:
                    self._json(200, store.states[key])
                    return
                self.send_response(404)
                self.end_headers()
                return
            if parsed.path.rstrip("/") == "/xapi/agents/profile":
                self._json(200, {"languagePreference": "en", "audioPreference": "off"})
                return
            if parsed.path.rstrip("/") == "/xapi/statements":
                self._json(200, {"statements": store.statements})
                return
            return SimpleHTTPRequestHandler.do_GET(self)

        def do_PUT(self):  # noqa: N802
            parsed = urlparse(self.path)
            if parsed.path.rstrip("/") == "/xapi/activities/state":
                query = parse_qs(parsed.query)
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length)
                key = (
                    query.get("stateId", [""])[0],
                    query.get("activityId", [""])[0],
                    query.get("registration", [""])[0],
                )
                store.states[key] = json.loads(raw.decode("utf-8"))
                self.send_response(204)
                self.end_headers()
                return
            self.send_error(404)

    return Handler


class Cmi5Lms:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.store = Cmi5Store()
        handler = make_handler(self.root, self.store)
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    @property
    def base(self) -> str:
        host, port = self.httpd.server_address
        return f"http://{host}:{port}"

    def launch_url(self) -> str:
        from urllib.parse import quote

        actor = quote(json.dumps(self.store.actor, separators=(",", ":")))
        return (
            f"{self.base}/index.html"
            f"?endpoint={quote(self.base + '/xapi/', safe='')}"
            f"&fetch={quote(self.base + '/fetch', safe='')}"
            f"&actor={actor}"
            f"&registration={self.store.registration}"
            f"&activityId={quote(self.store.activity_id, safe='')}"
        )

    def start(self) -> "Cmi5Lms":
        self.thread.start()
        return self

    def stop(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
