# Learning the ecommerce agent architecture

This guide explains how the current POC turns a customer message into tool calls, product evidence, a reply, and saved conversation state. Read it alongside the source code. It describes the initial source-only implementation; proposed extensions are labeled separately.

The system has **one conversational agent and six deterministic tools**. With Ollama or OpenRouter enabled, a language model chooses tool calls and writes responses. Python validates and executes those calls, controls persistence, and handles confirmation. The default scripted provider exercises the same controller and real catalog without running an LLM.

By the end, you should be able to trace one turn, explain where memory lives, distinguish model decisions from enforced rules, and design an experiment that measures the part you changed.

The guide contains five diagrams. The three illustrated figures have editable SVG versions in [docs/diagrams](docs/diagrams); the message sequence and workflow states use Mermaid below, with `.mmd` source files in the same folder. [docs/build_diagrams.py](docs/build_diagrams.py) regenerates these assets using Pillow and Arial fonts on macOS.

## 1 The system at a glance

![Architecture overview](docs/diagrams/architecture.png)

The large application box is **one Python server process**, not a collection of deployed microservices. Its modules make different responsibilities easy to inspect. The overview illustrates the local Ollama route; OpenRouter is an optional remote inference route through the same controller. Ollama is a separate inference service when enabled. SQLite is a local database file; the catalog and relevance labels are local JSON files.

| Component | Code to inspect | Responsibility |
|---|---|---|
| Terminal client | [client.py](client.py), `main` | Sends messages and explicit confirmations; prints replies and tool traces |
| HTTP interface | [server.py](server.py), `handler_for` | Parses requests, checks basic input limits, calls the controller, returns JSON |
| Agent controller | [agent.py](agent.py), `Agent.dispatch` and `Agent.run` | Loads state, manages retries, runs the model/tool loop, commits the turn |
| Model provider | [providers.py](providers.py), `Ollama.complete`, `OpenRouter.complete` or `Demo.complete` | Produces an assistant message, optionally containing tool requests |
| Business tools | [commerce.py](commerce.py), `execute` and `validate` | Checks tool arguments and performs allowed operations |
| Retrieval engine | [commerce.py](commerce.py), `Catalog` | Builds an in-memory token index and ranks real product text |
| Persistence | [agent.py](agent.py), `Store` | Saves session snapshots and deduplicated request responses in SQLite |
| Data preparation | [import_esci.py](import_esci.py), `build` | Downloads, audits and normalizes the public dataset |

The HTTP server listens on `127.0.0.1:8080` by default. It uses a thread per incoming request. This is synchronous request handling: the client waits while inference and tool calls finish. There is no queue, background worker or token streaming in this implementation.

## 2 What makes this an agent

An LLM call takes messages and returns a predicted assistant message. The **agent** includes that model plus the controller, available tools, conversation state and stopping rules. Its useful behavior comes from their interaction.

For example, the model may decide that “a quiet bathroom fan with a light” needs a catalog search. It emits a structured request such as:

```json
{
  "function": {
    "name": "search_products",
    "arguments": {"query": "quiet bathroom fan with light"}
  }
}
```

That message does not execute Python. The controller reads the name and arguments, validates them, calls an allowed function, and sends its result back as a `tool` message. A later model call can then explain the retrieved products.

Search, memory and handoff are **tools**, not additional agents: they do not have their own prompts, reasoning loops or independent goals. There is no separate planner agent or critic agent in the current code. Any choice of intermediate steps happens inside the same model/controller loop.

## 3 Follow a message through the server

The following sequence illustrates a possible Ollama turn. Actual tool choice and ordering depend on the model; the diagram is an explanatory example, not a captured Qwen run.

```mermaid
sequenceDiagram
    participant Client
    participant Controller
    participant SQLite
    participant Ollama
    participant Tools
    Client->>Controller: POST message with request ID
    Controller->>SQLite: Check saved request and load session
    SQLite-->>Controller: Previous state
    Controller->>Ollama: System prompt, history and tool schemas
    Ollama-->>Controller: remember_needs and search_products calls
    Controller->>Tools: Validate and execute calls in order
    Tools-->>Controller: Updated needs and product evidence
    Controller->>Ollama: History including tool results
    Ollama-->>Controller: Final assistant response
    Controller->>SQLite: Commit state and response together
    SQLite-->>Controller: Commit complete
    Controller-->>Client: Reply, public state and trace
```

1. The client creates a conversation with `POST /conversations`. Later requests use its ID and a unique `request_id`.
2. The HTTP handler maps `/messages` to `Agent.dispatch` with `action="message"`.
3. The controller fingerprints the request content. A matching previous request returns its saved response immediately. Reusing the ID with different content returns HTTP 409.
4. The controller loads the session, makes a rollback copy, invalidates any pending proposal, and appends the new user message.
5. `Agent.run` calls the selected provider with the system instructions, accumulated messages, and six tool schemas.
6. Requested tools run sequentially. Their results are appended to the conversation before another model call.
7. A nonempty assistant answer without tool calls completes the loop. SQLite saves the updated snapshot and replayable response atomically.

The response includes `ok`, `reply`, `provider`, `state`, `version` and the current turn's `trace`. These make the workflow inspectable without exposing internal model reasoning through the public API.

## 4 Understand the model and tool loop

![The bounded model and tool loop](docs/diagrams/agent_loop.png)

The loop is the central piece to learn in `Agent.run`:

```text
repeat within the configured budgets
    assistant = provider.complete(system + messages, tool_schemas)
    if assistant requests tools
        append the assistant tool-call message
        validate and execute each tool
        append each tool result
    otherwise
        require a nonempty answer
        append it and return
```

An ordinary answer can use one model call. A search followed by an explanation normally needs at least two. If the model reads a product after searching, it may need a third. Multiple calls returned in one assistant message are executed in order, not in parallel.

The default limits are six model rounds, twelve tool calls and a shared 300-second deadline per complete reply. The Ollama adapter receives the remaining deadline for each request; the controller rejects late output before executing tools or committing an answer. A response that still requests tools on the last allowed round cannot finish with an answer and the turn rolls back. The independent launcher supervises resource limits while inference runs. See [runtime settings](runtime_config.py) and [edge runtime notes](docs/EDGE_RUNTIME.md).

Invalid tool arguments produce an error result that the model can inspect and correct within the remaining budget. Exhausting the loop or receiving an invalid provider response produces a failed turn rather than an invented answer.

## 5 What each tool can do

| Tool | Reads or changes | Important behavior |
|---|---|---|
| `search_products` | Reads catalog; sets stage to `recommending` | BM25 search, exact brand/color filters, default five results; budget fit remains unverified |
| `get_product` | Reads one catalog record | Returns cleaned product text, record ID, source link and missing-fact warning |
| `remember_needs` | Updates session `needs` | Replaces supplied fields; omitted fields keep their previous values |
| `get_policy` | Returns a known absence | Reports `not_in_dataset`; never supplies fabricated shipping, return or discount terms |
| `propose_selection` | Sets pending proposal and `awaiting_confirmation` | Captures product identity and record hash; does not create a cart or purchase |
| `handoff` | Sets stage and handoff reason | Records a request only; `ticket_created` is false |

Tool schemas describe what the model is allowed to request. `validate` is the actual Python check: it rejects unknown tools/fields, missing required arguments, invalid types, out-of-range integers and invalid enum values. A schema shown to a model is useful guidance; server-side validation makes that boundary enforceable.

Other behavior is still prompt-guided. For example, the prompt asks the model to propose a selection only after the customer chooses a product. The tool validates product existence but does not independently prove that the customer chose it. Citation quality, accurate paraphrasing and useful clarification also need evaluation; a successful tool call does not guarantee a good final answer.

## 6 How retrieval grounds an answer

`Catalog` loads `data/esci/products.json` once per server process. It builds term counts, document lengths and document-frequency statistics in memory. These are rebuilt from the JSON on server startup; there is no persisted vector index or embedding model.

BM25 gives more weight to useful query terms, accounts for how often they occur in a product record, and adjusts for record length. It searches the title, brand, color, description and feature bullets. A larger score means a stronger lexical match in this index, **not a probability that the product suits the customer**.

Query tokens are lowercased, HTML-cleaned, split into letters/numbers, and filtered through a small stop-word list. Positive-scoring products are sorted by score, then product ID to break ties. Brand and color, when supplied, are case-insensitive exact field matches. The code does not parse every product specification into a hard constraint: putting “quiet” in a query is relevance matching, not a verified noise-level filter.

`Catalog.view` returns evidence with the product ID, dataset, locale and an Amazon URL constructed from the ID. Descriptions and features are cleaned and each shortened to 2,200 characters for the model. The raw downloaded responses retain the original source text.

This is retrieval-augmented generation using lexical search. RAG does not require embeddings. The model receives retrieved evidence at inference time; the importer does not train or fine-tune Qwen.

## 7 Where memory lives

There are three different forms of stored information:

| Information | Location | How it is used |
|---|---|---|
| Conversation messages | Session snapshot in SQLite | Sent back to the model on later calls |
| Explicit needs and workflow fields | Same session snapshot | Tools read/update structured values such as query, brand, color and budget |
| Product knowledge | Catalog JSON and in-memory index | Shared read-only retrieval source across conversations |

A simplified session might look like this:

```json
{
  "id": "conversation UUID",
  "stage": "recommending",
  "needs": {"query": "bathroom fan with light", "budget_usd": 100},
  "proposal": null,
  "selection": null,
  "dataset": "amazon-esci",
  "version": 2,
  "messages": [],
  "events": []
}
```

The empty message/event arrays above abbreviate the example. A real session retains the accumulated messages, including tool results, and its execution events.

The controller sends `SYSTEM + messages` to the model. It does **not** separately inject the entire structured state on every call. The model sees previous memory-tool results through history; search also merges its arguments with the saved needs. Supplying a new budget replaces that field, but forgetting to update a prior color can leave a stale filter. There is currently no dedicated clear-needs tool or automatic cross-session personal memory.

The SQLite tables are `sessions(id, state)` and `requests(session_id, request_id, fingerprint, response)`. State and replay responses are JSON. Persistence means a completed conversation survives a server restart; it does not mean the model weights learned the customer.

## 8 Workflow state and explicit confirmation

```mermaid
stateDiagram-v2
    [*] --> discovery
    discovery --> recommending: search_products
    recommending --> recommending: another search
    recommending --> awaiting_confirmation: propose_selection
    discovery --> awaiting_confirmation: propose_selection
    awaiting_confirmation --> shortlist_ready: valid API confirmation
    awaiting_confirmation --> discovery: any new message
    discovery --> handoff: handoff tool
    recommending --> handoff: handoff tool
```

This diagram shows common paths, not a complete enforced transition table. The code assigns stage values inside tools and confirmation handling. A later tool in the same turn can overwrite a stage; `handoff` is not a terminal state, and there is no separate `thinking` or `failed` stage.

Confirmation is a separate `POST /conversations/{id}/confirm` request containing the pending `proposal_id`. It does not run an LLM call. The server compares the proposal with a fresh view of the **currently loaded catalog record**, including its hash. A mismatch or missing proposal returns HTTP 409. A match saves `selection`, clears `proposal` and sets `shortlist_ready`.

The catalog is cached in memory. Editing the JSON file on disk is not automatically observed until the process reloads it. This check detects a changed loaded record; it does not fetch current Amazon inventory. Every successful confirmation still has `price=null`, `stock=null` and `purchasable=false`.

Any new message invalidates a pending proposal, even a question unrelated to the selected product. This simple rule avoids confirming an old pending choice after requirements change, but can feel restrictive. A previously confirmed `selection` is not automatically cleared by a later message; a richer design would explicitly track whether it remains relevant.

## 9 Reliability and failure behavior

Request IDs make retries predictable. A repeated successful request replays its original result without another model call. A saved model failure is replayed too; use a new ID to try inference again. This protects committed application state, not every possible inference invocation after a crash.

The controller uses 64 striped locks. The same conversation always takes the same lock within that process; unrelated conversations can occasionally share a stripe. Different server processes do not share these locks. SQLite's commit transaction checks the stored version to reject a lost update; two processes could still perform duplicate inference before one commit is rejected.

Tools only read catalog data or modify the working session snapshot. On a caught model/loop failure, the controller restores the previous snapshot, retains the failed attempt's events, and saves an `ok=false` response. The failed user turn is not added to the committed conversation messages. Raw tool trace events can describe draft changes that were rolled back, so inspect `turn_failed` and `rolled_back=true` before treating an event as a committed business action.

There are no intermediate durable checkpoints. A killed server loses an incomplete turn; its next retry can rerun inference. Adding an external write such as a real order would require an additional idempotency/recovery design at the merchant boundary.

## 10 Data preparation and evaluation are separate workflows

![Data preparation and evaluation](docs/diagrams/data_evaluation.png)

`import_esci.py` downloads a bounded slice from the public Hugging Face mirror of Amazon ESCI. It preserves raw responses, filters records, quarantines conflicting product text, checks query split isolation, and writes normalized products, queries, judgments and a source manifest. Actual counts and excluded IDs are recorded in the locally generated manifest. Datasets and generated manifests are not bundled in this release.

These are historical ecommerce records and shopping queries, not live merchant feeds or real customer-agent conversations. Prices, stock and policies are absent. Public-data access occurs during import; the live chat tools read local files and do not crawl Amazon during a conversation. The viewer API is not revision-pinned, so cached response bytes and hashes define the reproducible snapshot.

The chat runtime reads product text but does not read relevance labels. The diagram also shows a possible offline evaluation workflow: a separate harness can compare ranked candidates with the original human judgments. That evaluation harness and its reports are outside this initial release.

For a future evaluation, distinguish whole-catalog chat search from reranking a query's observed judged candidates. Candidate pools in the bounded slice may be incomplete, and a fair method comparison should control which fields each method can read. Retrieval quality, grounded conversation quality and actual sales conversion require different evidence.

`sample.py` runs a short conversation through the configured provider and saves a local trace. Default-mode samples use the scripted router. Actual model behavior must be assessed using the chosen model; the source-only package makes no model-performance or benchmark claim.

## 11 Read an execution trace

`GET /conversations/{id}/events` returns saved events. Typical event types are `turn_started`, `model_response`, `tool_result`, `proposal_invalidated`, `selection_confirmed`, `turn_completed` and `turn_failed`.

A search turn often shows:

```text
turn_started
model_response           step 0, latency and token usage when supplied
tool_result              remember_needs, validated arguments and result
tool_result              search_products, real product evidence
model_response           step 1
turn_completed           final workflow stage
```

Use this to answer “Did search fail, or did the model ignore good search results?” No `search_products` event points toward routing/tool choice. Poor returned products point toward query formulation or retrieval. Correct product evidence followed by an unsupported answer points toward response generation. Successful state checks with an unhelpful conversation require conversation-quality evaluation, not more database tests.

Events and tool results can contain customer text. Model `thinking`, when supplied, is retained in internal conversation history for provider compatibility but omitted from public transcript/event output. The local database is not a separate privacy or identity boundary. OpenRouter reasoning details, when required by the provider, are also retained internally and omitted from public transcript/event output.

## 12 Learn by running small experiments

From the project folder, start `python3 server.py`, then `python3 client.py` in another terminal. Read [README.md](README.md) for Qwen/Ollama setup and provider configuration.

| Exercise | Action | What to inspect |
|---|---|---|
| Trace retrieval | Send `search bathroom fan with light`, then `/events` | Query arguments, returned evidence, two provider rounds |
| Correct a need | Search one product type, then another | `remember_needs` result and the new search query |
| Inspect missing facts | Ask `shipping` or set `budget 100 USD` | Policy absence or `budget_verified=false`; no invented price |
| Confirm a choice | Send `select B000MOO21W`, then `/confirm PROPOSAL_ID` | Pending proposal, explicit confirmation, saved shortlist |
| Invalidate a proposal | Make a selection proposal, send another message, then confirm the old ID | HTTP 409 and `proposal_invalidated` |
| Separate model from infrastructure | Repeat with `CHAT_PROVIDER=ollama` after setup | Actual model decisions versus scripted routing |
| Inspect evidence quality | Read returned product records and their source references | Missing facts, lexical mismatches and claims needing verification |

The terminal client creates fresh request IDs automatically. To study replay behavior, use an HTTP client to resend exactly the same request ID and body. A confirmation does not add a model-response event, which is another useful boundary to observe.

## 13 Improvements to consider after the baseline

The current implementation favors visible control flow so you can learn each responsibility. Useful next experiments include clearing structured needs, injecting a concise validated state summary into context, controlling token budgets, comparing retrieval methods over identical fields, and adding held-out conversation annotations.

A merchant adapter could later supply current price, stock and policy facts. Durable jobs/checkpoints, authentication and external-write idempotency would be needed before exposing transaction workflows publicly. These are proposed changes, not features drawn as existing components above.

Multiple agents become a separate experiment only if an independent role needs its own context, tools and evaluation. For example, a specialist might inspect technical compatibility while the main agent manages the conversation. The costs include extra inference, coordination failures and harder evaluation. Measure a concrete failure in the single-agent baseline before introducing that architecture.

## References and further reading

The implementation links in the component table are the source of truth for this guide. [README.md](README.md) covers operation and [data source documentation](docs/DATA_SOURCE.md) explains attribution, sampling and the provenance manifest generated after download.

External references already used by the project: [Amazon Science ESCI](https://github.com/amazon-science/esci-data), [Ollama tool calling](https://docs.ollama.com/capabilities/tool-calling), and the [Qwen3-4B-Instruct-2507 model card](https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507). Treat model suitability as an empirical question for held-out tasks. The guarded launcher uses the explicit Instruct variant; the plain scripted server remains available for learning the workflow without inference.
