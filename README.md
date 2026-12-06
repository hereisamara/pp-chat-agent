# Product conversation agent

A learning POC for a conversational ecommerce agent using real historical product records from Amazon ESCI. The application combines a model and tool loop, BM25 product search, explicit customer needs, persistent conversations, product shortlists, and execution traces.

This first version contains source code and documentation. Datasets, model weights, credentials, conversation databases, generated reports, and test/evaluation files are not distributed. See [the architecture guide](ARCHITECTURE.md) for the implementation and [data source documentation](docs/DATA_SOURCE.md) for attribution and limitations.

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

Install [Ollama](https://docs.ollama.com/) separately and download a tool-capable model. Qwen3-8B is one supported starting model; ensure your machine has sufficient memory and storage.

```sh
ollama pull qwen3:8b
CHAT_PROVIDER=ollama CHAT_MODEL=qwen3:8b python3 server.py
```

Ollama must be serving at `http://127.0.0.1:11434`, or the endpoint specified by `OLLAMA_URL`. Stop another chat-server instance before reusing its port. A short model-backed conversation can run without the HTTP chat server:

```sh
CHAT_PROVIDER=ollama CHAT_MODEL=qwen3:8b python3 sample.py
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
| GET | `/health` | Provider and catalog status; not model readiness |
| POST | `/conversations` | Create a session with `{}` |
| GET | `/conversations/{id}` | Public state and transcript |
| POST | `/conversations/{id}/messages` | `{"request_id":"turn-1","message":"bathroom fan with light"}` |
| POST | `/conversations/{id}/confirm` | `{"request_id":"confirm-1","proposal_id":"..."}` |
| GET | `/conversations/{id}/events` | Persisted model/tool events |

Sessions are saved to the ignored `esci_chat.sqlite3` file. Use `server.py --db PATH` to change it or `client.py --conversation ID` to resume a compatible session. `sample.py` saves its transcript and traces to ignored `outputs/` files.

Tool schemas are validated in Python. Completed state and replay responses commit together. The same request ID/body replays the saved result; conflicting reuse returns HTTP 409. Model failures roll back draft state and retain diagnostic events. Six model rounds, twelve tool calls and timeouts bound execution.

This is a local development server: loopback binding, browser-origin writes blocked, no authentication or public deployment hardening. Transcripts and required provider reasoning can be stored in the local database; public responses omit reasoning. Prompted citation/grounding behavior is not independently verified by the controller. External transaction integrations would need their own authorization, idempotency and recovery design.

## Documentation and diagrams

- [Architecture learning guide](ARCHITECTURE.md): model loop, tools, state, persistence and exercises.
- [Data source and attribution](docs/DATA_SOURCE.md): acquisition, license, normalization and limitations.
- [Diagram sources and previews](docs/diagrams): editable SVG/Mermaid and small PNG illustrations.

Regenerating diagram images is optional and needs Pillow plus the fonts used by `docs/build_diagrams.py`. It is not a dependency of the chat application. Tests, evaluation scripts, benchmark reports and datasets are outside the scope of this initial source-only version.
