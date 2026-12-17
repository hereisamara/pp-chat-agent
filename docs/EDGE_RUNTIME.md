# CPU edge runtime

Use the explicit non-thinking `qwen3:4b-instruct-2507-q4_K_M` model. The generic `qwen3:4b` tag selected a thinking-only checkpoint in the initial experiments; `think: false` did not establish non-thinking execution. [Qwen's Instruct model card](https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507) documents the distinction.

## Default configuration

| Setting | Value |
| --- | --- |
| Inference | CPU only, zero GPU layers, four threads |
| Context / output cap | 4096 / 384 tokens |
| Sampling | Temperature 0.7, top-p 0.8, top-k 20, seed 42 |
| Prompt batch | 128 |
| Complete reply budget | 300 seconds across all model/tool rounds |
| Concurrency | One request and one loaded model |
| Cache / flash attention | f16 / disabled |
| Idle weight unload | 30 seconds |

Install Ollama on PATH and import the catalog following [README.md](../README.md), then run:

```sh
python3 run_local.py --cpu
# Wait for APP READY, then open http://127.0.0.1:8080
```

The launcher manages its own loopback Ollama and HTTP app. It refuses an already running Ollama service, disables cloud features and checks the expected Instruct digest prefix. Keep the launcher running; Ctrl-C stops its owned services. It handles termination signals, but cannot guarantee cleanup after a forced kill or system failure. Resource checks also run before model requests.

## Resource stop rules

The macOS supervisor samples every three seconds and stops its services when free disk is below 8 GiB, the available-memory indicator is below 20%, thermal state rises above nominal, model-reported memory exceeds 7 GiB, GPU allocation is reported, or required signals cannot be read. These indicators are not physical surface-temperature or peak process-RAM measurements.

Three consecutive failed turns latch a stop. The experiment runner also stops after three consecutive failed smoke runs. Inspect the ignored `.runtime/resource_stop.json` and resolve the cause before explicitly restarting; there is no automatic restart or fallback. Model work is currently paused at the storage-reserve guard.

The guard is macOS-specific. Linux or smaller edge devices require equivalent memory and thermal monitoring plus their own benchmark; these results do not establish portability or performance on another device.

## Controlled experiments

With a guarded app already ready, opt in to sequential smoke requests:

```sh
python3 experiment.py --label cpu_baseline --repeats 3
```

This executes actual inference. Do not run it while resource-intensive work needs the device. Reports, model identities, source hashes, conversations and traces are written only to ignored local storage.

Launcher controls: `--threads 2|4|6`, `--context 2048|4096|8192`, `--max-tokens 256|384|512|1024`, `--batch 64|128|256`, and `--reply-timeout 60|120|300`. Change one setting at a time and keep prompts, catalog and model identity fixed for comparisons.

The published optimization omits controller-owned workflow stage from mutable system context while retaining validated customer needs and pending selections. This avoids invalidating the prompt prefix after every search. See [METRICS.md](../METRICS.md) for observed timings. Repeated-prompt warm-cache results are not a general customer benchmark.

A correct, grounded reply taking 60–300 seconds is a slow functional success. Track speed separately from task correctness. Stop at five minutes or immediately on a resource breach. Held-out task success, detailed claim grounding and real business outcomes remain open.

## Research references

- [Official Ollama model listing](https://ollama.com/library/qwen3:4b-instruct-2507-q4_K_M): explicit Instruct model and quantization.
- [Ollama FAQ](https://docs.ollama.com/faq): context, concurrency, memory and unloading controls.
- [Community report](https://www.reddit.com/r/ollama/comments/1wyaxyd/no_think_doesnt_work/): corroborates the generic-tag thinking-mode issue; anecdotal, not speed evidence.
