# Mix-10 five-node measurements

[中文说明](README.zh-CN.md) · [Reproduction guide](../README.md) · [Audit code](../experiments/prototype.py)

Run `python reproduce.py --experiment prototype` from `paper/` after [setup](../README.md#setup). This is an offline audit of one measured batch of 10 jobs on five RTX A6000 nodes. Each policy ran once after warmup. The measurements exclude warmup and earlier pilot queues.

| Input | Interpretation |
| --- | --- |
| [jobs.csv](jobs.csv) | 40 jobs across H0-SRPT, H1, FP and LP-Full. The provider label fixes the comparison group even when history is hidden. |
| [blocks.csv](blocks.csv) | 262 block assignments with frame ranges, setup, first-call premium, final release delay, predicted occupancy, dispatch costs and gaps |
| [frames.csv](frames.csv) | 1,056 frame reports, including frame order within the block, render-call and wall times and the controller's reception time |
| [calibration.json](calibration.json) | Five node factors per production and the global prior for jobs without history |
| [SHA256SUMS](SHA256SUMS) | SHA-256 hashes of these four inputs |

Times ending in `_s` are in seconds relative to a run's start or durations in seconds. Columns ending in `_ms` are milliseconds. A blank gap marks the first dispatch on that node. Join by policy and job ID, adding block ID for frames. N1–N5 are anonymous device labels. The package omits host names, process IDs, account and filesystem information, raw logs and scene assets.

The audit replays each recorded dispatch using the frame reports available at that instant. It checks the job, contiguous frame range and predicted occupancy, and derives job completion from the final GPU release. The script recomputes Table 9 and writes the uncalibrated and calibrated results to `outputs/prototype/`.

For each held-out policy, calibration uses the same jobs measured under the other three policies. It adjusts for node speed, takes medians of startup and release components and prefers ordinary-frame observations. Errors are absolute differences relative to the simulated value. This check measures agreement on the same jobs. A fresh hardware experiment would require the cluster, rendering environments and original assets.

**Rounding.** The FP reduction relative to H0 is 7.4849987% from unrounded measurements, or 7.48% at two decimals. The reference CSV retains six decimal places for this field. Round only after calculating the ratio.

These measurements accompany the paper code on GitHub. The [RenderTimePairs v1.0.0 DOI](https://doi.org/10.5281/zenodo.25240203) identifies the separate single-GPU dataset. Record the Git commit when using the prototype files.
