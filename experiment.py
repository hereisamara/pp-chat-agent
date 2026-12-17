"""Run bounded local CPU experiments; save actual responses, traces and measurements."""
import argparse
import hashlib
import json
from pathlib import Path
import time
import urllib.error
import urllib.request
import uuid

from resource_guard import RUNTIME, STOP_FILE, check_resources, snapshot

BASE = "http://127.0.0.1:8080"
PROMPT = ("Find one bathroom fan with a light. Use search_products with limit 1, then give a short "
          "recommendation with its record ID and source link. Mention what you cannot verify. "
          "Keep the final reply under 100 words.")


def request(path, body=None, ollama=False):
    url = ("http://127.0.0.1:11434" if ollama else BASE) + path
    req = urllib.request.Request(url, None if body is None else json.dumps(body).encode(),
                                 {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=310 if body else 5) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        return json.load(exc)


def resource_window(start, end):
    path = RUNTIME / "resources.jsonl"
    rows = [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []
    rows = [r for r in rows if start <= r["at"] <= end]
    models = [m for r in rows for m in r["loaded_models"]]
    return {"samples": len(rows),
            "min_memory_free_percent": min((r["memory_free_percent"] for r in rows), default=None),
            "max_thermal_state": max((r["thermal_state"] for r in rows), default=None),
            "min_disk_free_gib": min((r["disk_free_gib"] for r in rows), default=None),
            "max_model_bytes": max((m["size"] for m in models), default=0),
            "max_gpu_bytes": max((m["size_vram"] for m in models), default=0)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--label", required=True)
    parser.add_argument("--prompt", default=PROMPT)
    parser.add_argument("--repeats", type=int, choices=(1, 2, 3), default=1)
    args = parser.parse_args()
    if not all(c.isalnum() or c in "-_" for c in args.label):
        parser.error("Use letters, digits, dashes or underscores for label")
    check_resources()
    health = request("/health")
    if not health.get("guarded") or health.get("execution") != "cpu_only":
        raise SystemExit("Guarded CPU app not ready; no inference started")
    output = Path(__file__).parent / "outputs"
    output.mkdir(exist_ok=True)
    path = output / (args.label + "_" + str(int(time.time())) + ".json")
    report = {"at": time.time(), "label": args.label, "health": health,
              "code_sha256": {name: hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
                              for name in ("agent.py", "providers.py", "commerce.py", "runtime_config.py", "server.py")},
              "ollama": request("/api/version", ollama=True),
              "models": request("/api/tags", ollama=True), "runs": []}
    failures = 0
    for repeat in range(args.repeats):
        before = check_resources()
        sid = request("/conversations", {})["id"]
        rid = str(uuid.uuid4())
        started_at = time.time()
        tick = time.monotonic()
        result, error = None, None
        print("Run %s/%s: %s" % (repeat + 1, args.repeats, args.label), flush=True)
        try:
            result = request("/conversations/" + sid + "/messages", {"request_id": rid, "message": args.prompt})
        except (OSError, ValueError) as exc:
            error = type(exc).__name__ + ": " + str(exc)
        elapsed = round(time.monotonic() - tick, 3)
        ended_at = time.time()
        events = (result or {}).get("trace", [])
        tools = [e for e in events if e["type"] == "tool_result"]
        products = [p for e in tools for p in e.get("result", {}).get("products", [])]
        reply = (result or {}).get("reply", "")
        cited = [p["id"] for p in products if p["id"] in reply and p["evidence"]["product_url"] in reply]
        checks = {"request_completed": bool((result or {}).get("ok")), "within_five_minutes": elapsed <= 300,
                  "catalog_searched": any(e["name"] == "search_products" for e in tools),
                  "real_product_and_link_cited": bool(cited),
                  "tool_errors_absent": not any("error" in e.get("result", {}) for e in tools)}
        passed = all(checks.values())
        run = {"repeat": repeat + 1, "conversation_id": sid, "request_id": rid, "prompt": args.prompt,
               "started_at": started_at, "ended_at": ended_at, "elapsed_s": elapsed,
               "resource_before": before, "resource_after": snapshot(),
               "resources": resource_window(started_at, ended_at), "result": result,
               "transport_error": error, "automated_smoke_checks": checks,
               "automated_smoke_pass": passed,
               "full_claim_grounding_review": "not_performed",
               "latency_band": "under_60s" if elapsed <= 60 else "slow_60_to_300s" if elapsed <= 300 else "over_300s"}
        report["runs"].append(run)
        path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
        print(json.dumps({"elapsed_s": elapsed, "checks": checks, "reply": reply,
                          "tool_names": [e["name"] for e in tools], "resources": run["resources"],
                          "errors": [e.get("error") for e in events if e["type"] == "turn_failed"]}, indent=2), flush=True)
        failures = 0 if passed else failures + 1
        if failures >= 3:
            STOP_FILE.write_text(json.dumps({"reason": "Three consecutive failed smoke criteria; stop and investigate", "at": time.time()}) + "\n")
        if STOP_FILE.exists() or error:
            print("Stopped; no further experiment requests", flush=True)
            break
    print("Saved local report:", path.name, flush=True)
    return 0 if report["runs"] and all(r["automated_smoke_pass"] for r in report["runs"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
