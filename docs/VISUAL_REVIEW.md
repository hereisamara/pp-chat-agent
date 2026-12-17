# Visual review and showcase

Reviewed 2026-12-18 in connected Chrome. One development-assistant reviewer assessed the actual rendered app and completed the interactions below. This is a subjective usability walkthrough with targeted DOM checks, not a customer study, full accessibility audit or model-quality benchmark.

**Viewports:** default desktop 1512 × 828; narrow override 390 × 844. The narrow page's client width and scroll width were both 375 CSS pixels after the browser scrollbar, indicating no horizontal page overflow in the checked state. The override was reset after testing.

## Findings and rechecks

| Area | Observation | Result |
| --- | --- | --- |
| Desktop hierarchy | Chat is prominent; evidence and source actions remain separate; composer and provider mode are visible | Good in checked states |
| Citation readability | Answer originally displayed raw Markdown. Source links now render as clickable, underlined links using safe DOM text nodes | Fixed and rechecked |
| Small-text contrast | Panel introduction and empty-state text were muted too heavily | Fixed and rechecked |
| Narrow navigation | Hidden sidebar originally removed access to new chat and history. A compact new-conversation button and native history selector now remain available | Fixed; created a new conversation and restored the recorded session |
| Evidence and uncertainty | Product ID, source link and missing-price/stock notices are readable; long product titles wrap | Good in checked desktop/narrow states |
| Confirmation | Choosing a product shows a pending proposal and explicit confirmation. Confirming removes the proposal and displays the saved shortlist with a no-purchase message | Passed scripted UI walkthrough |
| Developer view | Recorded summary shows 2 model calls, 1 tool call, 24.1 s model time and 112 output tokens; validated-state panel expands | Summary readable; full long-trace review remains limited |
| Keyboard and input | Shift+Enter retained a multiline draft without submission; Enter submitted once; Tab moved from the composer to Send with a visible outline | Targeted checks passed |
| Text safety | An authored `<b>UI-only check</b>` remained literal text; no `b` element was created | Targeted check passed; not a penetration test |
| Product count | Singular result previously read “1 products” | Fixed to “1 product” |

Calculated contrast against white: the two problematic muted colors were 3.92:1 and 2.94:1. Their replacement `#607086` is 5.05:1. Primary blue remains 6.30:1; main text against the page background is 14.07:1. This is a limited color calculation, not a whole-page compliance claim.

## Evidence

![Recorded Qwen answer and its product evidence](media/answer.jpg)

[Welcome screen](media/welcome.jpg) · [Recorded execution summary](media/trace.jpg) · [Confirmed shortlist](media/shortlist.jpg)

![Narrow layout with reachable conversation controls and a readable source link](media/narrow.jpg)

## Showcase video

[Watch the silent, captioned 33-second MP4](media/showcase.mp4), or view the [animated preview](media/showcase.gif).

| Time | Scene | Evidence mode |
| --- | --- | --- |
| 0–4 s | Welcome and app purpose | Actual UI screenshot |
| 4–12 s | Recommendation and source | Recorded successful Qwen answer |
| 12–17 s | Execution summary | Metrics from that recorded run |
| 17–23 s | Pending shortlist proposal | Scripted provider, real historical product |
| 23–29 s | Explicit confirmation and saved shortlist | Scripted controls and deterministic API |
| 29–33 s | Narrow layout | Actual responsive screenshot |

The clip uses six authentic screenshots with captions, not a continuous screen recording. Frames are held/edited for readability; playback is not a model latency measurement. Qwen stayed stopped during capture. The export is H.264, 1280 × 800, 12 fps, about 374 KB, with no audio track. The video decoded without reported errors and representative encoded frames were inspected. All published media totals about 1.07 MB.

Only the clean authored showcase is included. Personal browser chrome, profiles, unrelated tabs, credentials, private chat history, datasets and model weights are excluded. Historical source URLs were checked as link targets; live merchant availability and offers were not verified.

## Remaining limits

Only one browser and two viewport sizes were checked. Full keyboard traversal, screen-reader behavior, cross-browser/mobile-device coverage, long conversation stress tests and a full accessibility audit remain open. Scripted selection success does not establish real-model multi-turn success. See [METRICS.md](../METRICS.md) for the limited model benchmark and [LOCAL_APP_PLAN.md](LOCAL_APP_PLAN.md) for future evaluation goals.
