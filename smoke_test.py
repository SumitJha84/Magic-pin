"""Run locally against a fresh, isolated server. No API credentials needed."""
import json
from pathlib import Path
from threading import Thread
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from http.server import ThreadingHTTPServer
from app import Handler

def main():
    data = Path(__file__).parent / "dataset" / "expanded"
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        def call(path, body=None):
            url = f"http://127.0.0.1:{server.server_port}/v1/{path}"
            req = Request(url, None if body is None else json.dumps(body).encode(),
                          {"Content-Type": "application/json"})
            with urlopen(req, timeout=5) as response:
                return json.load(response)

        Thread(target=server.serve_forever, daemon=True).start()
        try:
            assert call("healthz")["status"] == "ok"
            assert call("metadata")["team_name"]
            for scope in ("category", "merchant", "customer", "trigger"):
                folder = "categories" if scope == "category" else scope + "s"
                for file in sorted((data / folder).glob("*.json")):
                    item = dict(scope=scope, context_id=file.stem, version=1,
                                payload=json.loads(file.read_text(encoding="utf-8")))
                    assert call("context", item)["accepted"]
            assert call("context", item)["accepted"]
            assert call("context", dict(item, version=2))["accepted"]
            try:
                call("context", item)
                raise AssertionError("Stale context accepted")
            except HTTPError as error:
                assert error.code == 409
            print(call("healthz"))
            pairs = json.loads((data / "test_pairs.json").read_text(encoding="utf-8"))["pairs"]
            tick = dict(available_triggers=[p["trigger_id"] for p in pairs], now="2026-04-26T10:30:00Z")
            actions = call("tick", tick)["actions"]
            assert actions and all(a["body"] and a["conversation_id"] for a in actions)
            assert call("tick", tick)["actions"] == []
            reply = dict(conversation_id=actions[0]["conversation_id"], message="STOP")
            assert call("reply", reply)["action"] == "end"
            print(f"Passed all five endpoints. {len(actions)} actions, zero duplicates on replay.")
        finally:
            server.shutdown()

if __name__ == "__main__":
    main()
