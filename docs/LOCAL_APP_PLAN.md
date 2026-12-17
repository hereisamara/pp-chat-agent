# Local app plan

Build a local shopping assistant using real historical ESCI product records. Measure engineering quality before testing business outcomes with customers.

## Architecture

```mermaid
flowchart LR
    UI[Local browser chat] --> API[Python HTTP API]
    API --> Agent[Bounded model and tool controller]
    Agent --> LLM[CPU-only Ollama Instruct model]
    LLM --> Agent
    Agent --> Tools[Validated catalog and workflow tools]
    Tools --> Catalog[BM25 over historical ESCI records]
    Agent --> Store[(SQLite sessions and events)]
    UI --> Confirm[Explicit shortlist confirmation]
    Confirm --> API
    Guard[Resource supervisor] -. monitors and stops .-> API
    Guard -. monitors and stops .-> LLM
```

There is one model agent. Search, product lookup, remembered needs, policy lookup, selection proposals and handoff are tools. Python validates actions, bounds execution, commits durable state and rolls back failed turns. Confirmation is a separate deterministic action. See [ARCHITECTURE.md](../ARCHITECTURE.md) for the detailed learning guide.

## Milestones

| Milestone | Evidence and status |
| --- | --- |
| Safe CPU runtime | CPU placement verified; resource guard, bounded settings and shared five-minute reply budget implemented |
| Local app | Chat, history, product evidence, shortlist confirmation and developer traces implemented; desktop/narrow walkthrough and targeted keyboard checks reviewed in [VISUAL_REVIEW.md](VISUAL_REVIEW.md) |
| Real-model smoke | One catalog-search scenario passed in four runs, including three optimized repeats; see [metrics](../METRICS.md) |
| Varied quality baseline | Plan 30 development and 20 held-out authored scenarios using real records; not completed |
| Improvement study | Compare one setting/failure category at a time, preserve configuration and failures, then evaluate frozen changes on held-out scenarios |
| Business pilot | Requires consenting users and a real merchant funnel; not completed |

Authored test conversations are not real customer conversations. This is a historical catalog: current prices, stock, shipping, returns and discounts cannot be verified. The app cannot create real orders, payments, inventory reservations or support tickets.

## Measurement targets

These are targets, not claimed results.

| Metric | Calculation / target |
| --- | --- |
| Functional reply | All task criteria satisfied within 300 seconds; 60–300 seconds is a slow success |
| Task success | Successful scenario runs / all evaluated runs; target at least 85% |
| Supported claims | Source-supported product claims / reviewed claims; target at least 98%, at least 300 claims reviewed |
| Unknown-fact handling | Correct disclosure / applicable cases; target at least 95% |
| Corrected needs | Correct memory update and subsequent use / applicable cases; target at least 95% |
| Tool decisions | Rubric-correct decisions / reviewed decisions; target at least 95% |
| Infrastructure completion | Completed durable responses / valid requests attempted; target at least 99% |
| Duplicate actions | Extra committed actions on replay; zero observed, with sample size disclosed |
| Latency | Cold and warm full-turn times separately; later targets median at most 10 seconds and p95 at most 30 seconds |

Report numerators, denominators, repeats, configuration, interruptions and failures. A small 100% smoke result does not establish production reliability. An LLM judge can assist review but does not replace ground truth or independent human review.

Test clarification, comparisons, corrections, missing facts/products, explicit selection, confirmation/replay, handoff, malicious catalog instructions, malformed tools, timeouts and persistence. Real customers are unnecessary for these engineering checks.

Conversion, revenue per visitor, qualified leads, customer satisfaction, handoff quality and support time saved require an instrumented merchant pilot. Use a control group when estimating incremental impact; shortlist completion alone does not prove sales uplift.

Current model work is paused at the storage-reserve guard. Follow [edge runtime stop rules](EDGE_RUNTIME.md) before explicitly resuming. Private logs, datasets, weights, credentials and conversation databases remain local.
