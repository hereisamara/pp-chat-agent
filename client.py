"""Small terminal client; API state and tool traces remain visible for learning."""
import argparse
import json
import urllib.error
import urllib.request


def request(base, path, body=None):
    req = urllib.request.Request(base + path, None if body is None else json.dumps(body).encode(),
                                 {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=150) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        return json.load(exc)


def main():
    import uuid
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8080")
    parser.add_argument("--conversation", help="Resume an existing conversation ID")
    args = parser.parse_args()
    sid = args.conversation or request(args.url, "/conversations", {})["id"]
    print("Conversation:", sid)
    print("Commands: /state, /events, /confirm PROPOSAL_ID, /quit")
    while True:
        try:
            text = input("you> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        root = "/conversations/" + sid
        if text == "/quit":
            break
        if text in ("/state", "/events"):
            print(json.dumps(request(args.url, root + ("/events" if text == "/events" else "")), indent=2, ensure_ascii=False))
            continue
        if not text:
            continue
        body = {"request_id": str(uuid.uuid4())}
        if text.startswith("/confirm "):
            body["proposal_id"] = text.split(maxsplit=1)[1]
            endpoint = "/confirm"
        else:
            body["message"] = text
            endpoint = "/messages"
        result = request(args.url, root + endpoint, body)
        print("agent>", result.get("reply", result.get("error")))
        if "state" in result:
            print("stage:", result["state"]["stage"], "| provider:", result["provider"])
        for event in result.get("trace", []):
            if event["type"] == "tool_result":
                print("  tool:", event["name"], json.dumps(event["result"], ensure_ascii=False))


if __name__ == "__main__":
    main()
