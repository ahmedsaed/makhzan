# The home server's AMD card: its power, the core cap and the 2026-11-29 hang

**Status (2026-11-29):** the card is out of the AI workload. Both judges run on the server's CPU
until the card has a proper power supply and a swap test has told a faulty card from its power
feed (last section). The cap and the guards below are the card setup, kept for going back
(home-server README, "Back to the card").

The home server's RX 470/570 4 GB gets its extra power through a SATA adapter on the original
320 W supply, which has no PCIe cable. Under full load the card draws about 85–90 W, its own
power limit. What trips the supply is the **step from idle to full load at the higher core
states**, where the core voltage is higher: the first request of a window. The server then
hard-resets, with no kernel message. The proper fix is hardware (a supply with a PCIe 6-pin
connector); until then the core is capped in software.

## What changed

Until 2026-11-28 the card was held in **manual** power mode with core levels 0–2 (753 MHz) by
the udev rule `99-amdgpu-clock-limit.rules` (`kev-llamacpp.md`, "Clock-state limit"). Since then
it runs in **automatic** mode with its top core states rewritten through OverDrive:

- the kernel option `amdgpu.ppfeaturemask=0xfff7ffff` (the default mask plus OverDrive);
- `ml/deploy/home-server/amdgpu-power-cap.sh`, run at every boot by
  `99-amdgpu-power-cap.rules`, sets `auto`, writes core states 3–7 to **753 MHz / 824 mV** in
  `pp_od_clk_voltage`, commits and checks the result, and logs to the journal
  (`journalctl -t amdgpu-power-cap`). If the OverDrive table is missing or the write does not
  take, it falls back to the old manual rule, so the card is never left uncapped.

The router's guard (`llamacpp-guard.sh`) and the worker's check at every load
(`judges.check_clock_limit`) accept either state: `auto` with every `OD_SCLK` state at most
753 MHz / 824 mV, or `manual`. Anything else refuses. The install steps are in the home-server
README.

## The tests behind it

Replays of a 3,607-token pplx request (`pplx-flash-v1.3-Q4_K_S`, the router's preset settings),
each from an idle card, 20 s apart, power sampled every 0.1 s (an averaging sensor, so the
sub-second spike itself is not visible). Memory always at its stock 300 / 1,650 MHz.

| Setting | Result |
|---|---|
| automatic, core capped at 753 MHz / 824 mV, applied at boot | **10/10 survived**, 16.0 s each, avg 78 W, peak 88 W, core never above 753 MHz |
| old manual rule (core levels 0–2) | 3/3 survived, avg 79 W, peak 85 W |
| automatic, core capped at 1,022 MHz / 943 mV | GPU crashed (kernel GPU reset) on request 2 |
| automatic, core capped at 1,078 MHz / 993 mV | whole server reset at the start of the load |
| automatic, stock core, memory capped at 1,000 MHz | whole server reset at the start of the load |

- **The core clock and voltage are the lever.** Capping the memory does not help, and the old
  manual rule did not hold the memory low either (it ran at 1,650 MHz).
- **The cap costs pplx almost nothing:** 16.0 s per request at 753 MHz, against 15.5 s at
  1,022 MHz.
- **The rest of the system is not the trigger.** A whole-system stress test without pplx (CPU on
  8 threads, memory, disk, GPU compute at 85 W, 8 ↔ 85 W bursts) did not reset the server.
- **Do not raise the cap on this power feed.** At 1,022 MHz the GPU crashed at its own stock
  voltage, which points at the supply sagging, not at aggressive settings.

## The video engine is not capped

The OverDrive table caps the core states, not the video engine's own voltage. Measured under the
cap on an idle card: a full-speed VAAPI HEVC decode in the Jellyfin container lifted the core
rail to **1,150 mV** for its ~2 s, and a real-time (`-re`) decode held 900 mV for 20 s. Full-speed
decodes (Jellyfin's trickplay, fast transcodes) can still reach 1,150 mV, the voltage at which
full compute reset the server at 05:05 on 2026-11-28. So the worker's voltage guard
(`max_vddgfx_mv` = 1,050 mV, `worker.md`, "The AMD card's guards") and the windows' timing stay the
protection against video-engine overlap. A real-time decode (900 mV) and the memory's 1,650 MHz
state, which needs 950 mV on the same rail under load, stay under the limit. It was 1,000 mV until
2026-11-29, when the validation runs on the card showed single 0.2 s samples during our own compute
at up to 1,018 mV (5 of about 9,000 above 960 mV); the owner raised it to 1,050, still well below
the 1,150 mV of a full-speed decode.

The tests, their scripts and 0.1 s power samples were run by the owner with another session on
the server (outside this repository).

## 2026-11-29: a GPU hang under the cap; inference moved to the CPU

**What happened.** At 06:00 Cairo the h2o window opened with the card in automatic mode and the
OverDrive cap applied. H2O loaded and scored 19 requests normally (2.6–6.9 s each). The 20th,
job 1721358 in its "ba" order (1,601 tokens), started at 06:01:42; at 06:01:47 the kernel logged
`Fence fallback timer expired on ring comp_1.2.0` (the card stopped signalling completed work),
at 06:02:50 the ring timed out on llama-server's job, and the GPU reset that followed failed
(`asic atom init failed`, then a failed BACO reset, `GPU Recovery Failed`). The server stayed up;
the card did not come back, every amdgpu sysfs read returned "Operation not permitted" (which is
why the host's monitoring showed no GPU), and the worker stopped as designed when it could no
longer read the voltage. A reboot did not recover it (the journal records no boot until a cold
power cycle, about 35 minutes later).

**What was ruled out.**

- **The request.** The 20 requests of that window were rebuilt from production (request hashes
  matching what the worker sent) and replayed in the same order on the card under the same
  setting, from a fresh model load, then job 1721358's "ba" 11 more times and both orders
  alternating 10 times each: 50 requests, no kernel GPU error, and every score identical to the
  morning's. The card computed correctly up to the hang, and that request does not trigger it.
- **The card's video memory.** `memtest_vulkan` v0.5.0 ran 97 minutes (122,298 passes, about
  2 TB written and checked per 30 s) with no error and no kernel GPU error, at 753 MHz, at most
  950 mV and 70 °C.

**What the boots' kernel logs show** (every recent boot): the card has also hung outside our
work and outside this setting. Under the old manual rule (core levels 0–2) ffmpeg hung it twice
on 2026-11-28 (the video decode and encode rings, 18:11 and 18:24 UTC, recovered); during the
owner's tests the benchmark clpeak hung it at 1,022 MHz; a whole-system stress at stock did not.
The manual rule's h2o night (3,344 requests, 2026-11-27/28) logged no GPU error, and about 450
requests under the automatic-mode cap on 2026-11-28/29 logged none. So the fault is intermittent,
not tied to llama.cpp or to one request, and **its cause is not identified**: neither the power
feed nor the card is proven or cleared. The memory test leaves the card's core and power circuits
untested, and the card's power sensor reports averages, which cannot show a brief drop.

**What comes next.** A reproducer (real H2O and pplx requests with idle gaps, occasional ffmpeg
hardware decodes, sensor and kernel logs) run on the server to measure a failure rate, then the
same reproducer with the card in the desktop on a native PCIe power cable: a failure there points
at the card, a clean run at the server's power feed.

**Meanwhile, inference runs on the server's CPU** (owner, 2026-11-29), a stopgap until the card
has a proper supply: the same router, image and GGUFs with no GPU (`-dev none`,
`n-gpu-layers = 0`), workers at `device = "cpu"`, the same windows, so the judges are the same
(D26, D28); the router gets 4 CPUs, 4 threads and 8 GB. Measured on the i7-3770 at 4 threads: H2O about 20
tokens/s, 31–80 s a request (628–1,601 tokens) in an unconstrained container and 80–82 s at 1,601
tokens in the stack (about 150 pairs a window); pplx 192 s for its longest known request (3,574
tokens) unconstrained and 192.7 s in the stack, inside its 225 s CPU timeout; scores within 0.005 (H2O) and 0.002 (pplx) of the card's. New pairs (about 50 a day)
fit; the re-score backlog barely moves until the card is back (accepted by the owner).
