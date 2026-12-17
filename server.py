"""Local JSON API. Run: python3 server.py. Intentionally binds only to loopback."""
import argparse
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs

from agent import APIError, Agent, Store, public_state
from providers import configured_provider
from commerce import catalog
from runtime_config import reply_timeout

WEB = Path(__file__).parent / "web"
ASSETS = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "application/javascript"),
          "/styles.css": ("styles.css", "text/css")}


def products_for(state):
    products = {}
    for message in reversed(state["messages"]):
        if message["role"] == "user":
            if products:
                break
            continue
        if message["role"] == "tool":
            data = json.loads(message["content"])
            values = data.get("products", []) + ([data["product"]] if "product" in data else [])
            for p in values:
                products.setdefault(p["id"], p)
    return list(products.values())[:8]


def handler_for(agent):
    class Handler(BaseHTTPRequestHandler):
        def send_json(self, status, body):
            data = json.dumps(body, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            self.handle_request(False)

        def do_POST(self):
            self.handle_request(True)

        def handle_request(self, post):
            try:
                host = self.headers.get("Host", "")
                allowed = {"127.0.0.1:%s" % self.server.server_port, "localhost:%s" % self.server.server_port}
                if host not in allowed:
                    raise APIError(403, "Only the local app host is allowed")
                origin = self.headers.get("Origin")
                if origin and origin != "http://" + host:
                    raise APIError(403, "Cross-origin requests are disabled")
                if post and self.headers.get("Content-Type", "").split(";")[0] != "application/json":
                    raise APIError(415, "Use application/json")
                path = urlparse(self.path).path
                if not post and path in ASSETS:
                    filename, mime = ASSETS[path]
                    data = (WEB / filename).read_bytes()
                    self.send_response(200)
                    self.send_header("Content-Type", mime + "; charset=utf-8")
                    self.send_header("Content-Length", str(len(data)))
                    self.send_header("X-Content-Type-Options", "nosniff")
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
                    self.end_headers()
                    self.wfile.write(data)
                    return
                route = urlparse(self.path).path.strip("/").split("/")
                if not post and route == ["health"]:
                    model_status = "scripted" if agent.provider.name == "demo" else "not_checked"
                    if agent.provider.name == "ollama":
                        import urllib.request
                        try:
                            with urllib.request.urlopen(agent.provider.url.rsplit("/", 1)[0] + "/tags", timeout=2) as r:
                                models = json.load(r).get("models", [])
                            model_status = "ready" if any(m["name"] == agent.provider.model for m in models) else "model_missing"
                        except OSError:
                            model_status = "offline"
                    return self.send_json(200, {"ok": True, "provider": agent.provider.name, "synthetic_catalog": False,
                        "model": getattr(agent.provider, "model", None), "model_status": model_status,
                        "execution": "cpu_only" if agent.provider.name == "ollama" else agent.provider.name,
                        "inference_options": getattr(agent.provider, "options", None),
                        "reply_timeout_seconds": reply_timeout(),
                        "guarded": os.environ.get("CHAT_RESOURCE_GUARD") == "1",
                        "dataset": "amazon-esci", "products": len(catalog().products)})
                if not post and route == ["conversations"]:
                    return self.send_json(200, {"conversations": agent.store.recent()})
                if not post and route == ["catalog"]:
                    query = parse_qs(urlparse(self.path).query).get("q", ["bathroom fan"])[0][:500]
                    return self.send_json(200, {"products": [catalog().view(pid) for pid, _ in catalog().rank(query, limit=8)]})
                if post:
                    if self.headers.get("Transfer-Encoding"):
                        raise APIError(400, "Transfer-Encoding not supported")
                    try:
                        length = int(self.headers.get("Content-Length", "0"))
                    except ValueError:
                        raise APIError(400, "Invalid Content-Length")
                    if not 0 < length <= 16384:
                        raise APIError(413, "JSON body must contain 1–16384 bytes")
                    self.connection.settimeout(10)
                    try:
                        body = json.loads(self.rfile.read(length))
                    except (ValueError, UnicodeError):
                        raise APIError(400, "Invalid JSON")
                    if not isinstance(body, dict):
                        raise APIError(400, "JSON body must be an object")
                    if route == ["conversations"]:
                        return self.send_json(201, public_state(agent.store.create()))
                if len(route) >= 2 and route[0] == "conversations":
                    sid = route[1]
                    if not post and len(route) == 2:
                        state = agent.store.get(sid)
                        return self.send_json(200, {"state": public_state(state),
                            "products": products_for(state),
                            "messages": [{"role": m["role"], "content": m.get("content", "")} for m in state["messages"] if m["role"] in ("user", "assistant") and m.get("content")]})
                    if not post and route[2:] == ["events"]:
                        return self.send_json(200, {"events": agent.store.get(sid)["events"]})
                    if post and route[2:] in (["messages"], ["confirm"]):
                        action = "message" if route[2] == "messages" else "confirm"
                        payload = {k: v for k, v in body.items() if k != "request_id"}
                        payload["action"] = action
                        result = agent.dispatch(sid, body.get("request_id"), payload)
                        result["products"] = products_for(agent.store.get(sid))
                        return self.send_json(200 if result["ok"] else 502, result)
                raise APIError(404, "Endpoint not found")
            except APIError as exc:
                self.send_json(exc.status, {"error": exc.message})
            except (ConnectionError, TimeoutError):
                return
            except Exception:
                # Do not expose stack traces, prompt contents or credentials to callers.
                self.send_json(500, {"error": "Internal server error"})

        def log_message(self, *args):
            pass  # Conversation identifiers/content are not written to HTTP access logs.

    return Handler


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--db", default=str(Path(__file__).with_name("esci_chat.sqlite3")))
    args = parser.parse_args()
    catalog()
    agent = Agent(Store(args.db), configured_provider())
    server = ThreadingHTTPServer(("127.0.0.1", args.port), handler_for(agent))
    print("Chat server: http://127.0.0.1:%s | provider=%s | real historical ESCI catalog" % (args.port, agent.provider.name), flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
