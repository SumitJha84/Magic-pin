"""Local HTTP adapter implementing the judge's five endpoint contract."""
from __future__ import annotations
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hashlib
import json
import os
import time
from urllib.parse import urlparse

from bot import compose
from conversation_handlers import respond

STARTED = time.monotonic()
CONTEXTS = {scope: {} for scope in ("category", "merchant", "customer", "trigger")}
CONVERSATIONS: dict[str, dict] = {}
SENT_SUPPRESSIONS: set[str] = set()

def _now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")

class Handler(BaseHTTPRequestHandler):
    server_version = "VeraLocal/1.0"

    def log_message(self, fmt, *args):
        if os.getenv("VERA_ACCESS_LOG", "0") == "1":
            super().log_message(fmt, *args)

    def _json(self, status, data):
        raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status); self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw))); self.end_headers(); self.wfile.write(raw)

    def _body(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length > 500 * 1024: raise ValueError("request body too large")
            value = json.loads(self.rfile.read(length) or b"{}")
            if not isinstance(value, dict): raise ValueError("JSON body must be an object")
            return value
        except (ValueError, json.JSONDecodeError) as e:
            raise ValueError(str(e)) from e

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/":
            page = """<!doctype html>
<html lang=\"en\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width,initial-scale=1\"><title>Vera | Local API</title>
<style>
:root{color-scheme:light;--ink:#172327;--muted:#607176;--line:#dce5e5;--accent:#087e72;--soft:#eff7f5}*{box-sizing:border-box}body{margin:0;background:#f5f8f7;color:var(--ink);font:16px/1.5 system-ui,-apple-system,Segoe UI,sans-serif}.wrap{max-width:920px;margin:0 auto;padding:48px 24px}header{display:flex;align-items:center;gap:14px;margin-bottom:28px}.mark{width:44px;height:44px;border-radius:14px;background:var(--accent);color:white;display:grid;place-items:center;font-weight:800;font-size:20px}h1{font-size:27px;line-height:1.2;margin:0}header p{margin:3px 0 0;color:var(--muted)}.card{background:white;border:1px solid var(--line);border-radius:16px;padding:22px;margin:16px 0;box-shadow:0 5px 18px #2035330a}.status{display:flex;align-items:center;gap:10px;font-weight:650}.dot{width:11px;height:11px;border-radius:50%;background:#b7c3c4}.dot.ok{background:#1b9a6e;box-shadow:0 0 0 4px #e4f5ed}.muted{color:var(--muted);font-size:14px}.routes{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:10px;margin-top:16px}.route{border:1px solid var(--line);border-radius:10px;padding:12px 14px;text-decoration:none;color:var(--ink);display:block}.route:hover{border-color:var(--accent);background:var(--soft)}code{color:#075f56;font-size:14px}.method{display:inline-block;min-width:43px;font-size:11px;font-weight:750;color:var(--accent)}h2{font-size:18px;margin:0 0 5px}footer{color:var(--muted);font-size:13px;padding:4px 2px}@media(max-width:560px){.wrap{padding:28px 16px}h1{font-size:23px}}
</style></head><body><main class=\"wrap\"><header><div class=\"mark\">V</div><div><h1>Vera Merchant Assistant</h1><p>Local challenge API</p></div></header>
<section class=\"card\"><div class=\"status\"><span id=\"dot\" class=\"dot\"></span><span id=\"health\">Checking service…</span></div><p id=\"counts\" class=\"muted\">Loading context counts</p></section>
<section class=\"card\"><h2>API routes</h2><p class=\"muted\">The judge API is ready for context pushes and conversation requests.</p><div class=\"routes\"><a class=\"route\" href=\"/v1/healthz\"><span class=\"method\">GET</span><code>/v1/healthz</code><div class=\"muted\">Service status and loaded contexts</div></a><a class=\"route\" href=\"/v1/metadata\"><span class=\"method\">GET</span><code>/v1/metadata</code><div class=\"muted\">Bot identity and approach</div></a><div class=\"route\"><span class=\"method\">POST</span><code>/v1/context</code><div class=\"muted\">Store a versioned context</div></div><div class=\"route\"><span class=\"method\">POST</span><code>/v1/tick</code><div class=\"muted\">Compose proactive messages</div></div><div class=\"route\"><span class=\"method\">POST</span><code>/v1/reply</code><div class=\"muted\">Handle a conversation reply</div></div></div></section>
<footer>To start the service: <code>python app.py</code>. Stop it with Ctrl+C in the server terminal.</footer></main><script>fetch('/v1/healthz').then(r=>r.json()).then(d=>{document.getElementById('dot').classList.add('ok');document.getElementById('health').textContent='Service is online';document.getElementById('counts').textContent='Contexts loaded — '+Object.entries(d.contexts_loaded).map(([k,v])=>k+': '+v).join(' · ')+' · uptime '+d.uptime_seconds+'s'}).catch(()=>{document.getElementById('health').textContent='Service unavailable';document.getElementById('counts').textContent='Refresh after starting the local server.'})</script></body></html>"""
            raw = page.encode("utf-8")
            self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(raw))); self.end_headers(); self.wfile.write(raw)
            return
        if path == "/v1/healthz":
            return self._json(200, {"status": "ok", "uptime_seconds": int(time.monotonic()-STARTED), "contexts_loaded": {k: len(v) for k,v in CONTEXTS.items()}})
        if path == "/v1/metadata":
            return self._json(200, {"team_name": os.getenv("VERA_TEAM_NAME", "Vera Challenge Submission"), "team_members": [x.strip() for x in os.getenv("VERA_TEAM_MEMBERS", "").split(",") if x.strip()], "model": "deterministic-rules", "approach": "Context-grounded deterministic rules, trigger-specific composition, consent-aware customer outreach, and stateful replay handling.", "contact_email": os.getenv("VERA_CONTACT_EMAIL", ""), "version": "1.0.0", "submitted_at": os.getenv("VERA_SUBMITTED_AT", "")})
        return self._json(404, {"error": "not_found"})

    def do_POST(self):
        path = urlparse(self.path).path
        try:
            body = self._body()
            if path == "/v1/context": return self._context(body)
            if path == "/v1/tick": return self._tick(body)
            if path == "/v1/reply": return self._reply(body)
            return self._json(404, {"error": "not_found"})
        except ValueError as e:
            return self._json(400, {"accepted": False, "reason": "invalid_request", "details": str(e)})
        except Exception:
            return self._json(500, {"error": "internal_error"})

    def _context(self, body):
        scope = body.get("scope"); context_id = body.get("context_id")
        version = body.get("version", 1); payload = body.get("payload")
        if scope not in CONTEXTS:
            return self._json(400, {"accepted": False, "reason": "invalid_scope", "details": "scope must be category, merchant, customer, or trigger"})
        if not isinstance(context_id, str) or not context_id or not isinstance(payload, dict) or not isinstance(version, int) or version < 1:
            return self._json(400, {"accepted": False, "reason": "invalid_context", "details": "context_id, positive integer version, and object payload are required"})
        current = CONTEXTS[scope].get(context_id)
        if current and version < current["version"]:
            return self._json(409, {"accepted": False, "reason": "stale_version", "current_version": current["version"]})
        if current and version == current["version"]:
            return self._json(200, {"accepted": True, "ack_id": f"ack_{context_id}_v{version}", "stored_at": _now()})
        CONTEXTS[scope][context_id] = {"version": version, "payload": payload}
        return self._json(200, {"accepted": True, "ack_id": f"ack_{context_id}_v{version}", "stored_at": _now()})

    def _tick(self, body):
        active = body.get("available_triggers", [])
        if not isinstance(active, list): raise ValueError("available_triggers must be a list")
        actions = []
        for tid in active:
            record = CONTEXTS["trigger"].get(tid)
            if not record: continue
            trigger = record["payload"]
            expires_at = trigger.get("expires_at")
            now = body.get("now")
            if expires_at and now:
                try:
                    expires = datetime.fromisoformat(str(expires_at).replace("Z", "+00:00"))
                    current = datetime.fromisoformat(str(now).replace("Z", "+00:00"))
                    if expires <= current:
                        continue
                except ValueError:
                    pass
            mid = trigger.get("merchant_id") or (trigger.get("payload") or {}).get("merchant_id")
            cid = trigger.get("customer_id") or (trigger.get("payload") or {}).get("customer_id") or (trigger.get("payload") or {}).get("patient_id")
            merchant_rec = CONTEXTS["merchant"].get(mid)
            if not merchant_rec: continue
            merchant = merchant_rec["payload"]
            category = CONTEXTS["category"].get(merchant.get("category_slug"), {}).get("payload", {})
            customer = CONTEXTS["customer"].get(cid, {}).get("payload") if cid else None
            message = compose(category, merchant, trigger, customer)
            if not message["body"]:
                continue
            suppression = message["suppression_key"]
            if suppression in SENT_SUPPRESSIONS: continue
            conv = "conv_" + hashlib.sha256(f"{tid}:{body.get('now','')}".encode("utf-8")).hexdigest()[:18]
            is_customer = message["send_as"] == "merchant_on_behalf"
            template_name = "merchant_customer_update_v1" if is_customer else "vera_merchant_update_v1"
            params = [customer.get("identity", {}).get("name", "there"), merchant.get("identity", {}).get("name", "the business"), message["body"]] if is_customer and customer else [merchant.get("identity", {}).get("owner_first_name", merchant.get("identity", {}).get("name", "there")), message["body"]]
            action = {"conversation_id": conv, "merchant_id": mid, "customer_id": cid if is_customer else None, "send_as": message["send_as"], "trigger_id": tid, "template_name": template_name, "template_params": params, **message}
            actions.append(action)
            SENT_SUPPRESSIONS.add(suppression)
            CONVERSATIONS[conv] = {"merchant_id": mid, "customer_id": cid if is_customer else None, "trigger_id": tid, "topic": trigger.get("kind", "the update").replace("_", " "), "turns": [], "auto_reply_count": 0, "ended": False}
        return self._json(200, {"actions": actions})

    def _reply(self, body):
        conv_id = body.get("conversation_id")
        state = CONVERSATIONS.get(conv_id)
        if not state:
            state = {"turns": [], "auto_reply_count": 0, "topic": "the update"}
            CONVERSATIONS[conv_id or ""] = state
        if state.get("ended"):
            return self._json(200, {"action": "end", "rationale": "This conversation is already closed."})
        result = respond(state, body.get("message", ""))
        return self._json(200, result)

def main():
    # Cloud hosts route traffic to the service's public interface; still works locally.
    host = os.getenv("HOST", "0.0.0.0")
    port = int(os.getenv("PORT", "8080"))
    server = ThreadingHTTPServer((host, port), Handler)
    print(f"Vera local API listening on http://{host}:{port}")
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close()

if __name__ == "__main__": main()
