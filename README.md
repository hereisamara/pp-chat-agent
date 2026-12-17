# Product conversation agent

A learning POC for a conversational ecommerce agent using real historical product records from Amazon ESCI. The application combines a model and tool loop, BM25 product search, explicit customer needs, persistent conversations, product shortlists, and execution traces.

This repository contains application source, a local browser UI, an optional smoke benchmark runner and documentation. Datasets, model weights, credentials, conversation databases, raw reports and unit tests are not distributed. See [the architecture guide](ARCHITECTURE.md), [measured results](METRICS.md), and [data source documentation](docs/DATA_SOURCE.md).

## Showcase

[![Product Lab walkthrough preview](docs/media/showcase.gif)](docs/media/showcase.mp4)

[Watch the captioned video — 33 seconds, MP4, about 374 KB](docs/media/showcase.mp4) · [Desktop screenshot](docs/media/answer.jpg) · [Narrow screenshot](docs/media/narrow.jpg) · [Visual review](docs/VISUAL_REVIEW.md)

The video is an edited sequence of actual app screenshots. The recommendation and its metrics replay a successful recorded Qwen run; the subsequent shortlist controls use scripted routing and deterministic confirmation. No new model inference ran during capture, and playback speed is not inference latency. Only the clean authored showcase session is shown.

## How it works

![Application architecture: browser, bounded agent controller, local model, validated tools, product catalog and SQLite](docs/diagrams/architecture.png)

1. Describe a product in browser chat. The controller sends the request and validated session needs to the configured model.
2. The model requests tools. Python validates their arguments, searches the real historical catalog and returns product evidence.
3. The assistant recommends or compares products using record IDs and source links. Missing prices, stock and store policies remain unknown.
4. Choosing a product creates a pending shortlist proposal. A separate **Confirm selection** action saves it; no cart or order is created.
5. Conversation history persists in SQLite. **Developer view** exposes model timings, tool results and validated state for learning and debugging.

The guarded launcher uses local CPU Qwen. The default `server.py` provider uses scripted routing for an interactive workflow demonstration. These are separate modes: a scripted demonstration does not establish model quality. See [metrics](METRICS.md) for the recorded Qwen results.

The [visual review](docs/VISUAL_REVIEW.md) documents the tested states, fixes and remaining limits.

## Quick start

Python 3.9+ is required. The application uses the Python standard library; no Python package installation is needed for the chat server.

```sh
git clone https://github.com/hereisamara/pp-chat-agent.git
cd pp-chat-agent
python3 import_esci.py --rows-per-split 2000
python3 server.py
```

The importer downloads a bounded public-data slice into the ignored `data/` directory. A first download requires internet access. After it finishes, rebuilding from its cached responses can use `python3 import_esci.py --offline`.

In a second terminal, from the repository folder:

```sh
python3 client.py
```

Try `search bathroom fan with light`, `shipping`, or `budget 100 USD`. Copy a returned product ID into `select PRODUCT_ID`, then use `/confirm PROPOSAL_ID` to save that shortlist choice. `/state` and `/events` show the workflow and tool results.

The default provider is explicitly labeled **SCRIPTED ROUTING / REAL DATA**. It demonstrates the server workflow without an LLM. Product IDs and text come from the downloaded dataset; scripted routing is not evidence of model quality.

## Local Qwen with Ollama

On macOS, install [Ollama](https://docs.ollama.com/) separately, import the catalog as above, then use the guarded launcher. The local browser app includes conversation history, product evidence, explicit shortlist confirmation, and a developer trace.

```sh
python3 run_local.py
# Open http://127.0.0.1:8080
```

The default is the explicit non-thinking `qwen3:4b-instruct-2507-q4_K_M` model with **CPU-only inference on four threads**, a 4096-token context and a 384-token output cap. A complete reply shares one five-minute deadline across its model/tool rounds. The local adapter always sends `num_gpu: 0`; there is no GPU or cloud fallback. Its first run downloads weights into ignored `.runtime/models/`; later runs reuse them. The launcher starts its own loopback Ollama service and app, supervises resources, and stops its owned services on Ctrl-C, termination signals or a resource limit. Keep the launcher running while using the app. It refuses to manage an existing Ollama server and reports readiness only after the HTTP health check succeeds. See the [local app plan](docs/LOCAL_APP_PLAN.md) and [edge runtime notes](docs/EDGE_RUNTIME.md). The resource guard currently requires macOS; other systems need equivalent resource checks.

For an independently managed Ollama service, the unguarded API and terminal sample remain available:

```sh
CHAT_PROVIDER=ollama CHAT_MODEL=qwen3:4b-instruct-2507-q4_K_M python3 server.py
CHAT_PROVIDER=ollama CHAT_MODEL=qwen3:4b-instruct-2507-q4_K_M python3 sample.py
```

The adapter follows Ollama's [chat API](https://docs.ollama.com/api/chat) and [tool-calling format](https://docs.ollama.com/capabilities/tool-calling). There is no silent fallback to scripted replies when inference fails.

## Optional OpenRouter connection

Set `OPENROUTER_API_KEY` in the terminal running the application. For zsh, enter the key without displaying it:

```sh
read -s 'OPENROUTER_API_KEY?OpenRouter API key: '
export OPENROUTER_API_KEY
CHAT_PROVIDER=openrouter CHAT_MODEL=openrouter/free python3 sample.py
```

The free route selects an available model supporting the request; availability and limits vary. No paid fallback is configured. For a fixed-model experiment, set `CHAT_MODEL` to a specific supported OpenRouter model ID and check its pricing. A paid model ID can incur charges. See the [free-router documentation](https://openrouter.ai/docs/guides/routing/routers/free-router).

Use `CHAT_PROVIDER=openrouter CHAT_MODEL=openrouter/free python3 server.py` for interactive chat through `client.py`. OpenRouter receives prompts, conversation history and retrieved evidence. Tool execution and storage remain on the machine running this application.

Start a new conversation when switching providers: OpenRouter requires tool-call IDs that older scripted/Ollama histories may not contain. Its adapter follows the [documented tool-call round trip](https://openrouter.ai/docs/guides/features/tool-calling).

## Configuration

The application reads environment variables. [.env.example](.env.example) is a configuration reference; `.env` files are not loaded automatically. Keep any real local configuration file ignored and export the values you need in the terminal running the program.

| Variable | Purpose |
|---|---|
| `CHAT_PROVIDER` | `demo` by default, or `ollama` / `openrouter` |
| `CHAT_MODEL` | Model name for the selected provider |
| `CHAT_CONTEXT` | CPU context size; default 4096, bounded to 2048–8192 |
| `CHAT_MAX_TOKENS` | Output cap; default 384, bounded to 128–1024 |
| `CHAT_THREADS` | CPU threads; default 4, bounded to 1–6 |
| `CHAT_BATCH` | Prompt batch; default 128, bounded to 32–256 |
| `CHAT_REPLY_TIMEOUT` | Complete-reply budget; default and maximum 300 seconds |
| `OLLAMA_URL` | Ollama server base URL; defaults to loopback port 11434 |
| `OLLAMA_API_KEY` | Optional authentication for an Ollama endpoint |
| `OPENROUTER_API_KEY` | Required for OpenRouter |

Never commit keys or include them in conversation messages. The example file contains empty credential placeholders only.

## Data and commercial facts

The importer preserves original source responses, IDs, train/test assignments, relevance labels, license/notice files, and SHA-256 provenance. It excludes conflicting product metadata and records the exclusions. These files are created locally; none are bundled in this repository.

ESCI supplies historical listing text, not current merchant offers. Price, currency, stock, shipping and return policies are unknown. The agent can discover, compare and shortlist products, but cannot verify budget fit, reserve inventory, create a cart, take payment or place an order. Product links are constructed from source IDs and are not live-page verification.

The bounded slice is a convenience sample with potentially incomplete query candidate groups. It does not establish full-catalog performance or sales conversion. Read [DATA_SOURCE.md](docs/DATA_SOURCE.md) before drawing conclusions from the data.

## API and persistence

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/` | Local browser chat app |
| GET | `/health` | Provider, downloaded-model and catalog status; not a successful-inference check |
| GET | `/conversations` | Recent local conversations |
| POST | `/conversations` | Create a session with `{}` |
| GET | `/conversations/{id}` | Public state and transcript |
| POST | `/conversations/{id}/messages` | `{"request_id":"turn-1","message":"bathroom fan with light"}` |
| POST | `/conversations/{id}/confirm` | `{"request_id":"confirm-1","proposal_id":"..."}` |
| GET | `/conversations/{id}/events` | Persisted model/tool events |

Sessions are saved to the ignored `esci_chat.sqlite3` file. Use `server.py --db PATH` to change it or `client.py --conversation ID` to resume a compatible session. `sample.py` saves its transcript and traces to ignored `outputs/` files.

Tool schemas are validated in Python. Completed state and replay responses commit together. The same request ID/body replays the saved result; conflicting reuse returns HTTP 409. Model failures roll back draft state and retain diagnostic events. Six model rounds, twelve tool calls and timeouts bound execution.

This is a local development server: loopback binding, Host validation, same-origin browser requests, and no authentication or public deployment hardening. Transcripts and required provider reasoning can be stored in the local database; public responses omit separate reasoning fields. Prompted citation/grounding behavior is not independently verified by the controller. External transaction integrations would need their own authorization, idempotency and recovery design.

## Documentation and diagrams

- [Architecture learning guide](ARCHITECTURE.md): model loop, tools, state, persistence and exercises.
- [Local app and evaluation plan](docs/LOCAL_APP_PLAN.md): guarded Qwen runtime, milestones and measurement criteria.
- [Data source and attribution](docs/DATA_SOURCE.md): acquisition, license, normalization and limitations.
- [Diagram sources and previews](docs/diagrams): editable SVG/Mermaid and small PNG illustrations.

Regenerating diagram images is optional and needs Pillow plus the fonts used by `docs/build_diagrams.py`. It is not a dependency of the chat application. The opt-in `experiment.py` runner records local smoke measurements against a running guarded app; see [edge runtime notes](docs/EDGE_RUNTIME.md). Unit tests, retrieval-label evaluation, raw reports and datasets are excluded from this release.
