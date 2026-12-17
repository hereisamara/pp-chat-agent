# Metrics

Measured 2026-12-17; status updated 2026-12-18.

**Configuration:** Qwen3 4B Instruct 2507 Q4_K_M; CPU-only, 4 threads, 4,096-token context, 384-token output cap, 300-second complete-reply budget.

| Run | Complete reply | Result |
| --- | ---: | --- |
| Baseline | 67.36 s | Passed |
| Prompt-cache optimization, first run | 46.59 s | Passed |
| Optimized warm repeat 2 | 24.14 s | Passed |
| Optimized warm repeat 3 | 25.37 s | Passed |

- **4/4 smoke runs passed:** searched real catalog data, cited a matching product ID and source link, disclosed missing commercial facts, and completed without tool errors within five minutes.
- **24 local regression checks passed.**
- **Resources:** zero reported GPU allocation; approximately 3.26 GiB model-reported loaded memory; sampled thermal state remained nominal. This is not measured peak process RAM.
- **Status:** further experiments paused at the configured disk-reserve guard; project-owned services stopped.

**Limits:** one query repeated, not a varied customer benchmark. Warm runs benefit from cache reuse. Full claim-grounding rates, held-out task success, multi-turn model workflows and sales impact remain unmeasured. The CPU configuration, prompt-cache change and optional smoke runner are included in source. Raw conversations, datasets, models and unit test files are excluded.
