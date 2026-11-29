# Kev-4B through llama.cpp: quantisation, CPU and AMD GPU (2026-11-26)

*A dated record. Kev was the first judge on llama.cpp from 2026-11-27 until H2O replaced it the
same day (D25); its setup is the rollback. The card's later history is `gpu-power-cap.md`.*

These experiments asked whether a quantised Kev-4B could do two things:

- run faster than the home server's CPU worker. It reads about 10 tokens/s (94 s for a
  968-token request) and scored 112 requests (56 jobs) on the night of 2026-11-25, against a
  backlog of 2,583 jobs: about 46 nights at that rate;
- fit the home server's 4 GB AMD card.

**Summary.** llama.cpp reproduces Kev faithfully.

- Q8_0 passes D20. Q4_K_M fails it, but under the production rule it makes no wrong merges and
  loses a net 3 of 209 correct ones.
- On the home server's CPU, llama.cpp gains little: Q8_0 is 1.08× the PyTorch worker's speed
  per token, and F16 about 1.5× (from 2 requests only).
- On the AMD card, Q4 is about 14–19× faster per token. After servicing, and held to clock states
  0–2 (its power feed resets the server at higher states), it runs 4.4 s a request.
- **In production since 2026-11-27** (`decision-review.md`, "Production switch"): Kev and pplx on
  the home server's card, taking turns (`docs/ai/worker.md`, "The llama.cpp backend").
- **Replaced as the first judge later on 2026-11-27** by H2O-Lightning-4B Q4_K_M (D25,
  `docs/ai/decision-models.md`). p1 (Kev ≥ 0.80) stays as the rollback.

## What changed from earlier notes

- **Kev does have a llama.cpp path.** llama.cpp added `POST /v1/systemone` for decision models
  (Kev, Laya, julia-1, lev, openjev) in PR #29818, merged 2026-10-02. ggml-org publishes
  `ggml-org/Kev-4B-GGUF` as Q4_K_M (3.03 GB), Q8_0 (4.48 GB) and BF16 (8.43 GB), and
  `ggml-org/Kev-0.8B-GGUF`. Earlier notes said there was no GGUF and no llama.cpp path, which
  was out of date (`ml/experiments/README.md`, `model-shortlist.md`).
- **The GGUF builds Kev's temperature in.** Its metadata has
  `qwen35.decision.temperature.noul = 2.406`, and the server always applies it. No request
  parameter turns it off. Every validated Kev score is raw (`KEV_TEMPERATURE=1.0`), so llama.cpp
  scores are uncalibrated before comparing: `p_raw = sigmoid(2.406 · logit(p))`. A production
  backend must do the same, or patch the metadata to 1.0.
- **Batch size changes speed, not scores.** In embedding mode the server sets
  `n_batch = n_ubatch = 512` unless told otherwise, so a request of 1,625 tokens runs in 4
  chunks.
  - Q4 at `-ub 2048` against `-ub 512`, 200 requests: max |Δp| 0.030 on the raw scale used in
    the tables below (0.014 on llama.cpp's calibrated scale). No decision moves except pairs
    within about 0.01 of a threshold.
  - Speed: 2.7× faster at 2,048.
  - Memory: 5.3 GB against 3.6 GB.

## Method

- **Data:** the 1,800 Phase E requests of the chosen setup (900 pairs, both orders, K2 layout,
  description capped at 150 words). Payloads came from `ml/experiments/models/prompt_grid.py`'s `payload()`,
  the approved renderer.
- **Reference:** the bf16 GPU scores in `ml/out/prompt-grid/raw/kev-K2-150.jsonl`, from Kev's
  own server on the RTX 3060.
- **Scorer:** `ml/experiments/models/kev_gguf.py` (`score` / `compare`), sending one request at a time.
- **Pair score:** the minimum of the two orders, as in production. Decisions use the
  production rule, policy `p1`: Kev ≥ 0.8 **and** pplx ≥ 0.95, on pairs that pass today's
  vetoes.
- **Labels:** `makhzan-config/labels/answer-key-v2.jsonl`.
- **llama.cpp:** build 12767, the official `server-vulkan` and `server-cuda` images, one slot
  (`-np 1`), `-c 4096`.

## Accuracy

Against the bf16 reference, on all 1,800 requests unless noted.

| Variant | Spearman | max \|Δp\| | Pair agreement at 0.5 / 0.8 / 0.9 | D20 |
|---|---|---|---|---|
| BF16 GGUF (100 pairs) | 0.9991 | 0.033 | 100 / 100 / 100% | (control) |
| **Q8_0** | 0.9993 | 0.196 | 99.4 / 99.6 / 99.3% | **passes** |
| Q8_0 on CUDA (100 pairs) | 0.9988 | 0.090 | 99 / 100 / 100% | |
| **Q4_K_M** | 0.9955 | 0.481 | 97.6 / 97.3 / 97.6% | **fails** |

D20 (`ml/experiments/quant.py`) requires Spearman ≥ 0.99 and agreement ≥ 99% at both 0.5 and 0.9.

**Under the production rule**, on pairs that pass the vetoes, against the labels:

| Kev variant | Merges | Wrong merges | Changed vs bf16 | Kev ≥ 0.8 alone: precision / recall |
|---|---|---|---|---|
| bf16 | 209 | 0 | — | 0.962 / 0.717 |
| Q8_0 | 209 | 0 | 2 (both "same", within 0.025 of the line) | 0.958 / 0.714 |
| Q4_K_M | 206 | 0 | 9 (all "same": 3 gained, 6 lost) | 0.965 / 0.725 |

- **Q4's flips are noise around 0.8, not a bias.** Of the 24 Kev-only flips at 0.8, Q4 agreed
  with the label on 14 and bf16 on 10. Most were clear twins that Kev under-scores at either
  precision, e.g. "Electrolytic Capacitor 10uF 400v" vs "10uF – 400v".
- **The only harmful Q4 flip is stopped by pplx.** "900M-T-I" vs "900M-T-IS" soldering tips,
  labelled not, scored 0.92 under Q4.
- **Expected magnitude.** llama.cpp's perplexity README puts Q4_K_M's mean KL divergence at
  about 23× Q8_0's on an 8B model. Small models usually lose more.
- **The BF16 control** separates llama.cpp's port from quantisation. All of Q4's loss is
  quantisation.

## Speed

The same requests, one at a time (mean about 860 tokens).

| Machine | Runtime | Precision | Seconds a request | Requests/s | Memory |
|---|---|---|---|---|---|
| RTX 3060 | Kev's own server (reference) | bf16 | 0.34 | 2.96 | ~11 GB |
| RTX 3060 | llama.cpp CUDA | Q8_0 | 0.44 | 2.28 | — |
| RTX 3060 | llama.cpp Vulkan | Q8_0 | 0.49 | 2.06 | 6.7 GB |
| RTX 3060 | llama.cpp Vulkan | Q4_K_M, `-ub 2048` | 0.53 | 1.88 | 5.3 GB |
| RTX 3060 | llama.cpp Vulkan | BF16 | 0.77 | 1.30 | 10.5 GB |
| RTX 3060 | llama.cpp Vulkan | Q4_K_M, `-ub 512` | 1.23 | 0.81 | 3.6 GB |
| i7-3770 (home server) | **PyTorch fp32, the current worker** | fp32 | **94** for 968 tokens (2 requests, E0006), ~2 min in production | 10.3 tokens/s | 17 GB |
| i7-3770 | llama.cpp CPU, 4 threads | Q8_0 | 87 for the same 968-token pair; 20 requests | 11.1 tokens/s | — |
| i7-3770 | llama.cpp CPU, 8 threads | F16 | 50 for 776 tokens (2 requests, E0001; ~62 s scaled to 968) | 15.4–15.7 tokens/s | — |
| RX 470/570 4 GB (home server) | llama.cpp Vulkan | Q4_K_M, `-ub 512`, 85 W, fan auto | 4.4 (8 requests before the reset, 20 on the rerun) | ~195 tokens/s | 3.6 GB |
| RX 470/570 4 GB | llama.cpp Vulkan | Q4_K_M, `-ub 512`, 65 W cap, fan 100% | 6.1 (100 requests) | ~145 tokens/s | 3.6 GB |

The CPU rows are per-token rates, because the requests differ in length; the 3060 rows are
requests/s over the same 1,800 (or 200) requests.

Notes:

- **Where the 3060's llama.cpp numbers come from.** llama-bench pp512/pp1024 for Q8_0 gives
  3,500–3,635 tokens/s on CUDA and 2,875–3,019 on Vulkan, so Vulkan costs 10–20%. The rest of
  the gap to Kev's own server is llama.cpp's fixed cost per request. On this card,
  llama.cpp gives memory, not speed.
- **The CPU numbers are what this CPU can do.**
  - llama.cpp loaded `libggml-cpu-ivybridge.so`, the right build for the i7-3770 (AVX and F16C,
    no AVX2, no FMA). Q4_K_M pp512 was 17 tokens/s.
  - Without AVX2 there are no 256-bit integer instructions. Quantised dot products run at
    128-bit width, while F16 goes through F16C into 256-bit float maths. That is why F16 beats
    Q8_0 here.
  - Q4_0/IQ4_NL repacking needs AVX2, so it does nothing on this CPU.
  - The CPU's ceiling is about 220 GFLOPS, roughly 28 tokens/s for a 4B model. F16 reaches
    about half of that; Q8_0 and PyTorch fp32 about 40%.
  - F16 at 4 threads: one request at 10.3 tokens/s (the first after loading) and one at 15.0;
    8 threads gave 15.4–15.7. Two requests are thin evidence; a longer F16 run (and an F16
    D20 check) is needed before relying on the 1.5×.
  - A published Ivy Bridge result (i5-3470T, llama 7B Q4_0, pp512 2.3 tokens/s on 2 cores)
    scales to about 10 tokens/s here.
- **Why the PyTorch worker is slow.** It runs transformers' reference Qwen3.5 layers.
  `chunk_gated_delta_rule` and `causal_conv1d` fall back to pure PyTorch on CPU, and its log
  says so.
- **Correction.** "17–20 s a request" in `docs/ai/worker.md` was measured on the desktop's CPU
  (Zen 4) capped to 6 cores, not on the home server. The home server's figure is
  `ml/out/bench-cpu/server/kev-K2-150.json`: 94 s for 968 tokens. This session first compared
  llama.cpp against the 17–20 s figure and wrongly concluded that llama.cpp was slower on the
  CPU.
- **AMD card speed.** A Polaris card's published Vulkan pp512 is about 207–258 tokens/s for
  llama 7B Q4_0. A 4B model at full clock should do about 300–350, and the throttled card did
  about 195.
- **AMD accuracy.** The AMD card's Q4 scores match the 3060 running the same Q4 file within
  0.021 on the raw scale (0.0105 calibrated), over 100 requests, so the card computes correctly.

## The AMD card (PowerColor RX 470/570 4 GB, Polaris)

- **Reset.** On the first run the home server hard-reset about 30–40 s into GPU load. The last
  journal line was at 11:02:43 UTC, the next boot at 11:03:51, with no kernel message between
  them.
  - `kernel.panic` was 0 and there is no watchdog. A kernel panic or GPU hang would therefore
    have left the machine frozen, not rebooted.
  - So this was a hardware-level reset. Heat or a power transient is the likely cause; it is not
    proven which.
  - All 38 containers came back. The reset also booted the already-installed kernel
    6.8.0-151.
- **Monitored rerun at stock settings** (fan auto, 85 W): no reset, but the card went from
  53 °C to 86 °C within 5 s of load and held 87–89 °C, against a critical limit of 94 °C.
  - The fan read 3,570 RPM idle, then dropped to 562 RPM as load began and climbed slowly to
    about 2,000.
  - The clock throttled to about 700 MHz (of 1,210), and power peaked at 97 W.
- **Fan at 100% and a 65 W cap** (sysfs, root, not persistent): 100 requests over 11 minutes,
  75 °C (peak 79 °C), no errors.
  - The clock was about 500 MHz, limited by power this time.
  - The owner has since removed both settings.
- **Serviced (owner, 2026-11-26):** heatsink cleaned, chip re-pasted, the pads reused. Idle fell
  from 41–53 °C to 29–34 °C. Under load at stock settings the card now climbs gradually and holds
  66–71 °C (it used to reach 86 °C in 5 s).
- **Second reset, at normal temperatures.**
  - At the stock 85 W the serviced card ran 1,067 requests (about 77 minutes), then the server
    hard-reset again.
  - The guard's last line read 85 W, 69 °C, normal clocks. The log ends in empty bytes (power lost
    before the disk write), and the journal shows no error.
  - So the cause is power, not heat. The card is fed from the original 320 W HP supply through a
    **SATA-to-PCIe adapter**. A SATA connector carries about 54 W, and the card draws up to about
    100 W in spikes.
- **65 W soak: passed.**
  - All 1,800 Phase E requests, 2 h 54 min continuous: no errors, no reset, peak 72 °C, the guard
    never fired, no GPU errors in the kernel log.
  - 5.8 s per request (0.17/s, about 150 tokens/s, about 16× the CPU worker), against 4.3 s at
    85 W.
  - Scores within 0.038 of the 3060's Q4 (raw scale). Production rule: 205 merges, 0 wrong.
  - The cap limits the average: spikes still reached 90 W.
- **Third reset: pplx at 65 W, with the card idle.**
  - pplx Q4_K_S was loaded at `-ub 4096` (its single-pass requirement), and the first request ran
    about 20 s while the card still read 8 W, 300 MHz and 0% busy, most likely while its compute
    pipelines were prepared. Then the server lost power, the log cut off mid-line.
  - The likely cause is the inrush when the first large dispatch starts. The firmware cap is
    enforced over a time window, so it cannot stop a millisecond spike from idle to full draw.
    Kev's 512-token chunks make smaller bursts than pplx's 4,096-token ones.
- **The cause, captured live (2026-11-27).** netconsole sent kernel messages to the desktop, and
  sensors were streamed at 10 Hz.
  - At 85 W, the pplx trigger reset the server within ~0.1 s of the card jumping from idle
    (8 W, 300 MHz, 800 mV) to 905 MHz at 1,118 mV.
  - The kernel sent nothing. EFI pstore was empty (`kernel.panic=10` was armed). The owner saw
    the fans and lights go off.
  - So the power supply cuts out on the card's step into its top clock and voltage states. It is
    not the average power, and not a driver fault.
- **Clock-state limit: the fix in software.** With the card kept to clock states 0–2 (max 753 MHz,
  950 mV), the average draw stays the card's own 85 W maximum (`power1_cap_max`, from its firmware)
  but the voltage step is smaller.

  | Clock states | Peak clock / voltage | Result | pplx speed |
  |---|---|---|---|
  | 0–7 (stock) | 1,210 MHz / ~1.12 V | reset in ~0.1 s | — |
  | 0–4 | 1,078 MHz | reset on the 2nd request | — |
  | 0–3 | 1,019 MHz / 1,075 mV | survived a 108-request test | 245 tokens/s (+1%) |
  | **0–2** | **753 MHz / 950 mV** | **1,800 pplx + 1,800 Kev requests, no reset** | **242 tokens/s** |

  - **At states 0–2:**
    - **pplx Q4_K_S:** 4.6 s per request, about 33× its CPU worker. Within 0.038 of the 3060's
      scores. With Kev Q4: 218 merges, 217 correct, 1 grey-area.
    - **Kev Q4_K_M:** 4.4 s per request, 197 tokens/s, about 21–27× the CPU worker. Within 0.038
      of the 3060. Production rule: 205 merges, 0 wrong.
    - **Peaks:** 85 W, 950 mV, 71 °C.
  - **States 3 and up are not used.** The card is power-bound at its 85 W maximum, so state 3 gained
    only 1% while moving the voltage near the failing point, and state 4 failed.
- **Conclusion:** cleared for nightly use **at states 0–2**, applied at boot by
  `99-amdgpu-clock-limit.rules`, a udev rule. The rule also kept the card awake, since runtime
  power management could bring it back with automatic clocks.
  - **Superseded 2026-11-28** (`gpu-power-cap.md`): the card now runs in automatic mode with
    OverDrive capping every core state at 753 MHz / 824 mV (`99-amdgpu-power-cap.rules`,
    `amdgpu-power-cap.sh`), the same top clock at a lower voltage, with this manual limit as the
    script's fallback.
  - The limit applies to every user of the card, but it does not hold the video engine's voltage:
    another app's decode lifts the card to 1,150 mV, under the limit and under the OverDrive cap
    alike (2026-11-28; `worker.md`, "The AMD card's guards").
  - It is a workaround: the fix is a supply with a native PCIe cable, which this machine's supply
    lacks.
  - Traces: `ml/out/gguf-kev/` and `ml/out/gguf-pplx/` (`*state2-soak*`). The live captures
    (netconsole, sensors, journal) and the server-side guard logs were deleted after the
    investigation (2026-11-28/29); the findings are recorded here and in `gpu-power-cap.md`.

## Not done

- **D20 (decided 2026-11-26):** the owner accepted Q4_K_M on the label test
  (`decision-review.md`, "Kev quantisation"). Any other variant still needs the agreement rule,
  or the same label test plus sign-off.
- **The worker backend was production from 2026-11-27** (`docs/ai/worker.md`, "The llama.cpp
  backend") until H2O replaced Kev the same day (D25). Its parity: against a live sidecar on the
  3060, 40 requests through the whole protocol came within 0.016 of the stored Q4 scores.
- **Workaround for power.** The card's core is capped (since 2026-11-28 through OverDrive,
  `gpu-power-cap.md`; before, clock states 0–2) because the original 320 W
  supply, which has no PCIe cable, feeds it through a SATA adapter. A proper supply would allow the
  top states. That is worth little at the card's 85 W maximum, but it would remove the dependency
  on the rule being installed.
- **Crash logging on the home server was temporary** (netconsole to the desktop,
  `kernel.panic=10`, journald syncing every second); it was removed after the investigation.
- **CPU options not tried:** F32 (about 17 GB; likely close to F16), and Q4_0 (128-bit integer
  maths, not measured). Neither is likely to beat F16 by much (see the ceiling above).
- **Kev-0.8B was skipped.** Its own card reports a large accuracy drop: 0.697 against 0.838 on
  transfer-v4.

## Files

- `docs/ai/decision-models.md`: the follow-up, other decision models against Kev and pplx;
  H2O-Lightning-4B replaced Kev as the first judge on 2026-11-27 (D25).
- `ml/experiments/models/kev_gguf.py`: the scorer and comparison.
- `ml/out/gguf-kev/` (git-ignored): every run's raw scores (`q4km-vulkan-3060.jsonl`,
  `q8-ub2048.jsonl`, `bf16-ub2048.jsonl`, `q4km-ub2048.jsonl`, `q8-cuda-ub2048.jsonl`,
  `home-cpu-*.jsonl`, `home-amd-*.jsonl`) and the AMD sensor traces.
- `ml/out/gguf/` (git-ignored): the Q4_K_M and Q8_0 GGUF files.

Sources: [llama.cpp PR #29818](https://github.com/ggml-org/llama.cpp/pull/29818),
[ggml-org/Kev-4B-GGUF](https://huggingface.co/ggml-org/Kev-4B-GGUF),
[llama.cpp perplexity README (KLD table)](https://github.com/ggml-org/llama.cpp/blob/master/tools/perplexity/README.md),
[Vulkan scoreboard](https://github.com/ggml-org/llama.cpp/discussions/10879),
[legacy-hardware llama-bench](https://www.mgroeber.de/benchmarking-llamacpp-on-legacy-hardware-2.html),
[Vulkan GDN shader, PR #20334](https://github.com/ggml-org/llama.cpp/pull/20334).
