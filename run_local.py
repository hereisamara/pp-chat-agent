"""Supervise a local-only Ollama service and chat app with resource stop rules."""
import argparse
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request

from resource_guard import RUNTIME, STOP_FILE, check_resources, ResourceStop
from runtime_config import DEFAULT_MODEL

ROOT = Path(__file__).parent


def get(path, timeout=2):
    with urllib.request.urlopen("http://127.0.0.1:11434" + path, timeout=timeout) as response:
        return json.load(response)


def stop(process):
    if process and process.poll() is None:
        os.killpg(process.pid, signal.SIGTERM)
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait(timeout=3)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--pull-only", action="store_true", help="Download model with guard active, then stop the owned service")
    parser.add_argument("--cpu", action="store_true", help="CPU-only execution is always enabled; retained for explicit launch commands")
    parser.add_argument("--threads", type=int, choices=(2, 4, 6), default=4)
    parser.add_argument("--context", type=int, choices=(2048, 4096, 8192), default=4096)
    parser.add_argument("--max-tokens", type=int, choices=(256, 384, 512, 1024), default=384)
    parser.add_argument("--batch", type=int, choices=(64, 128, 256), default=128)
    parser.add_argument("--reply-timeout", type=int, choices=(60, 120, 300), default=300)
    args = parser.parse_args()
    try:
        print("Resource preflight:", json.dumps(check_resources()), flush=True)
    except ResourceStop as exc:
        print("STOP:", exc, flush=True)
        return 3
    executable = shutil.which("ollama")
    if not executable:
        parser.error("Install Ollama and make its executable available on PATH")
    RUNTIME.mkdir(exist_ok=True)
    models = RUNTIME / "models"
    models.mkdir(exist_ok=True)
    env = dict(os.environ, OLLAMA_HOST="127.0.0.1:11434", OLLAMA_MODELS=str(models),
               OLLAMA_NO_CLOUD="1", OLLAMA_NUM_PARALLEL="1", OLLAMA_MAX_LOADED_MODELS="1",
               OLLAMA_CONTEXT_LENGTH=str(args.context), OLLAMA_KEEP_ALIVE="30s", OLLAMA_KV_CACHE_SIZE="0",
               OLLAMA_KV_CACHE_TYPE="f16", OLLAMA_FLASH_ATTENTION="0",
               OLLAMA_URL="http://127.0.0.1:11434",
               CHAT_PROVIDER="ollama", CHAT_MODEL=args.model, CHAT_RESOURCE_GUARD="1", CHAT_CPU_ONLY="1")
    env.update(CHAT_THREADS=str(args.threads), CHAT_CONTEXT=str(args.context),
               CHAT_MAX_TOKENS=str(args.max_tokens), CHAT_BATCH=str(args.batch), CHAT_REPLY_TIMEOUT=str(args.reply_timeout))
    ollama = app = pull = None
    def interrupted(signum, frame):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, interrupted)
    if hasattr(signal, "SIGHUP"):
        signal.signal(signal.SIGHUP, interrupted)
    log = (RUNTIME / "ollama.log").open("a")
    try:
        try:
            get("/api/version")
            parser.error("An Ollama server is already running on port 11434. Stop it explicitly first; this supervisor only manages its own service.")
        except (urllib.error.URLError, OSError):
            pass
        ollama = subprocess.Popen([executable, "serve"], env=env, stdout=log, stderr=log, start_new_session=True)
        for _ in range(30):
            check_resources()
            if ollama.poll() is not None:
                raise RuntimeError("Ollama exited; inspect .runtime/ollama.log")
            try:
                get("/api/version")
                break
            except (urllib.error.URLError, OSError):
                time.sleep(1)
        else:
            raise RuntimeError("Ollama did not become ready in 30 seconds")
        names = {m["name"] for m in get("/api/tags").get("models", [])}
        if args.model not in names:
            print("Downloading local model:", args.model, flush=True)
            pull = subprocess.Popen([executable, "pull", args.model], env=env, stdout=log, stderr=log, start_new_session=True)
            while pull.poll() is None:
                check_resources()
                time.sleep(3)
            if pull.returncode:
                raise RuntimeError("Model download failed; no automatic retry")
        print("Model ready:", args.model, flush=True)
        model = next(m for m in get("/api/tags")["models"] if m["name"] == args.model)
        if args.model == DEFAULT_MODEL and not model.get("digest", "").startswith("0edcdef34593"):
            raise RuntimeError("Instruct model digest changed; inspect model identity before inference")
        if args.pull_only:
            return 0
        app = subprocess.Popen([sys.executable, str(ROOT / "server.py"), "--port", str(args.port)],
                               env=env, cwd=ROOT, start_new_session=True)
        print("Starting CPU-only local app; waiting for HTTP readiness…", flush=True)
        (RUNTIME / "supervisor.json").write_text(json.dumps({"pid": os.getpid(), "ollama_pid": ollama.pid,
             "app_pid": app.pid, "model": args.model, "cpu_only": True, "threads": args.threads,
             "context": args.context, "max_tokens": args.max_tokens, "batch": args.batch,
             "reply_timeout": args.reply_timeout,
             "started_at": time.time()}, indent=2) + "\n")
        ready = False
        deadline = time.monotonic() + 90
        while app.poll() is None and ollama.poll() is None:
            status = check_resources()
            loaded = get("/api/ps").get("models", [])
            if any(m.get("size_vram", 0) > 0 for m in loaded):
                raise ResourceStop("CPU-only policy violated: model reports GPU allocation")
            if sum(m.get("size", 0) for m in loaded) > 7 * 1024**3:
                raise ResourceStop("Loaded model memory exceeded the 7 GiB ceiling")
            with (RUNTIME / "resources.jsonl").open("a") as samples:
                samples.write(json.dumps({**status, "loaded_models": [{k: m.get(k) for k in ("name", "size", "size_vram")} for m in loaded]}) + "\n")
            if not ready:
                try:
                    with urllib.request.urlopen("http://127.0.0.1:%s/health" % args.port, timeout=1) as response:
                        health = json.load(response)
                    ready = health.get("guarded") and health.get("model") == args.model
                    if ready:
                        print("APP READY: http://127.0.0.1:%s | CPU only, %s threads, %s context" % (args.port, args.threads, args.context), flush=True)
                except (urllib.error.URLError, OSError, ValueError):
                    pass
                if not ready and time.monotonic() > deadline:
                    raise RuntimeError("App did not become HTTP-ready within 90 seconds; no inference started")
            time.sleep(3 if ready else 1)
        return app.returncode if app.returncode is not None else 1
    except ResourceStop as exc:
        if not STOP_FILE.exists():
            STOP_FILE.write_text(json.dumps({"reason": str(exc), "at": time.time()}, indent=2) + "\n")
        print("RESOURCE STOP:", exc, flush=True)
        return 3
    except (RuntimeError, urllib.error.URLError, OSError) as exc:
        print("Stopped:", exc, flush=True)
        return 1
    except KeyboardInterrupt:
        print("Stopping owned local services", flush=True)
        return 0
    finally:
        for process in (pull, app, ollama):
            stop(process)
        log.close()


if __name__ == "__main__":
    raise SystemExit(main())
