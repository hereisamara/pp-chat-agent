"""Run a small conversation with the configured provider and save a trace report."""
import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path

from agent import Agent, Store
from providers import configured_provider


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--message", action="append", help="Repeat for a multi-turn conversation")
    args = parser.parse_args()
    try:
        provider = configured_provider()
    except ValueError as exc:
        parser.error(str(exc))
    messages = args.message or [
        "I need a quiet bathroom exhaust fan with a light. Search your catalog, compare two options, and cite their product IDs and links.",
        "My budget is 100 USD. Can you verify the price and whether either is in stock?",
    ]
    root = Path(__file__).parent
    agent = Agent(Store(str(root / "esci_chat.sqlite3")), provider)
    sid = agent.store.create()["id"]
    report = {"at": datetime.now(timezone.utc).isoformat(), "provider": provider.name,
              "requested_model": getattr(provider, "model", None), "conversation_id": sid, "turns": []}
    print("Provider:", provider.name, "| model:", report["requested_model"], flush=True)
    print("Conversation:", sid, flush=True)
    for i, message in enumerate(messages):
        print("\nyou>", message, flush=True)
        tick = time.monotonic()
        result = agent.dispatch(sid, "sample-" + str(i), {"action": "message", "message": message})
        report["turns"].append({"user": message, "elapsed_seconds": round(time.monotonic() - tick, 2), **result})
        print("agent>", result["reply"], flush=True)
        print("tools:", [e["name"] for e in result["trace"] if e["type"] == "tool_result"], flush=True)
        print("models:", sorted({e["usage"]["model"] for e in result["trace"]
                                 if e["type"] == "model_response" and e.get("usage", {}).get("model")}), flush=True)
        if not result["ok"]:
            break
    output = root / "outputs"
    output.mkdir(exist_ok=True)
    path = output / ("sample_" + provider.name + "_" + sid + ".json")
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    print("\nSaved:", path, flush=True)
    return 0 if all(t["ok"] for t in report["turns"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
