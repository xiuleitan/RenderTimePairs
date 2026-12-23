# Cross-revision runtime prediction and limited-priority scheduling

[中文说明](README.zh-CN.md) · [Dataset](../README.md) · [Prediction](#reproduce-table-3) · [Scheduling](#reproduce-table-5) · [Scheduler](src/scheduler.py) · [Simulator](src/simulator.py)

This directory accompanies *Limited-Priority Scheduling with Cross-Revision Runtime Prediction for Shared GPU Rendering Clusters*. It covers offline prediction (Section 7.2) and five-GPU queue replay with partial history sharing (Section 7.4). Both experiments run on CPU using the included timing tables. You can skip the image archive, Blender and GPU setup.

## Reproduce Table 3

From the root of a clone or an extracted [repository ZIP](https://github.com/xiuleitan/RenderTimePairs/archive/refs/heads/main.zip), run the following in a POSIX shell with Python 3.12.

```sh
cd paper
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python reproduce.py --experiment prediction
```

On Windows, create the environment with `py -3.12 -m venv .venv` and activate it with `.venv\Scripts\Activate.ps1` in PowerShell. NumPy 2.3.5 is the only external dependency. Once installed, the experiment runs offline.

The script checks the timing file hashes, recomputes all predictions and compares the results with the manuscript at two decimal places. A mismatch exits with an error. A successful run reports **132 Table 3 values and 33 zero-feedback values**. For Full, the frame NMAE is **3.27%** after two random observations on the development split and **9.81%** after four sequential observations on the test split.

Two optional checks are available from `paper/`.

```sh
python reproduce.py --quick
python -m unittest discover -s tests
```

The quick run uses seed 0 only, checks the zero-feedback results and writes to `outputs/quick/`. Use the full command for the random columns of Table 3.

## Use the predictor directly

The [Full and Simplified implementation](src/predictor.py) uses only the Python standard library. Inputs are frame IDs and render-call times in seconds. Exclude each process's launch frame before building the history and revealing feedback.

```python
from src.predictor import AmplitudeResidualPredictor

old = {102: 10.0, 103: 30.0, 104: 20.0}
model = AmplitudeResidualPredictor(old, [102, 103, 104], mode="learned")
ticket = model.snapshot([102])  # At dispatch
model.observe({102: 20.0}, saved_predictions=ticket)  # At completion
print(model.predict([103, 104]))  # {103: 60.0, 104: 40.0}
```

Full uses `mode="learned"`. It fits a regularized amplitude from the deviations saved at dispatch, with ridge coefficient 0.01 and the paired-time ratio as its prior. Simplified uses `mode="ratio"` to transfer the prior curve with the current ratio directly. Keep the original snapshot when other feedback arrives between dispatch and completion.

[Baselines](src/baselines.py) include single-parent hierarchical kriging ([HK](src/kriging.py)), a single-reference TimeLink variant (TL), global ratio calibration (GR), residual interpolation (RI), new-version interpolation (NI), new-version mean (NM), affine calibration (AC), reference frame reuse (FR) and reference mean (PM).

## Prediction protocol and outputs

[Data loading](src/data.py) uses `pairs.csv`, `runs.csv` and `frames.csv`. It keeps the published split, reads `render_call_s` and excludes the first frame independently in both revisions. For NI and NM with zero observations, the prior uses development OLD times from the same production, excluding the target sequence. It takes the mean within a shot, the median within each sequence and the median across sequences.

The [evaluation](experiments/prediction.py) reveals one NEW measurement at a time. Only the evaluator has access to the complete target times.

- **Random interpolation.** For each of 46 development pairs, rank shared ordinary frames by the SHA-256 digest of `topic2-d-feedback-v1|pair_id|seed|frame` with seeds 0–29. Take the largest eligible pool of 2, 4 or 8 frames, capped at 25% of shared frames. Each budget uses a prefix of that pool. The remaining shared frames form a fixed holdout. Average over seeds first, then equally over the 46, 42 and 36 eligible pairs, respectively.
- **Sequential extrapolation.** Reveal the first 0, 2, 4 or 8 ordinary target frames in frame order. Score all remaining ordinary frames, including frames without a reference counterpart. Table 3 uses all 73 test pairs. The next contiguous block ends at the first gap or after `max(2, ceil(N / 20))` frames, where N includes the target launch frame.
- **Metrics.** Frame NMAE divides the sum of absolute frame errors by total measured time. Block and remaining-work errors take the absolute difference of the two sums and divide by the measured sum. All values are percentages of render-call times, excluding startup costs.

The full run writes five CSV files to `outputs/prediction/`. Repeating a run replaces the corresponding generated files.

| File | Contents |
| --- | --- |
| `table3.csv` | Full-precision Table 3 results. The two production columns split the 2-frame random result. |
| `zero_feedback.csv` | Frame, block and remaining-work errors at zero feedback for each method |
| `prefix_pairs.csv` | Sequential errors for both splits, by pair, method and budget |
| `random_pairs.csv` | Per-pair random errors averaged over draws |
| `matched.csv` | Development comparison on frames unseen by both feedback orders, as discussed after Table 3 |

The files in [expected/](expected/) contain rounded manuscript values used only for validation. Generated results and local environments are ignored by Git.

## Reproduce Table 5

After installing the dependencies above, run either command from `paper/`. The first command runs the full experiment. The second uses the first provider roster of each queue as a smoke test.

```sh
python reproduce.py --experiment scheduling
python reproduce.py --experiment scheduling --quick
```

The [experiment driver](experiments/scheduling.py) uses [73 fixed arrivals](workloads/arrivals.csv) in four rosters, each replayed at low and high load on five simulated GPUs. For each roster and repeat 1–20, it seeds a local Python shuffle with the first 64 bits of the SHA-256 digest of `history-availability-v1|project|roster|seed|repeat`. The first `floor(N/2)` jobs in the permutation share OLD timings. Both loads use the same provider IDs for each repeat.

Each of the 160 queue and provider combinations is replayed under H1 and six priority settings. H0-SRPT hides all history, so its single run per queue serves every repeat. JCT is completion time minus arrival time. We compute percentage reductions within each matched run before averaging across runs.

| Policy | Dispatch rule |
| --- | --- |
| H0-SRPT | Estimate remaining GPU work without any OLD history. |
| H1 | Give providers the Full predictor, keeping all priority weights at one. |
| FP | Divide providers' estimated remaining work by the priority weight. |
| LP-Orig | Limit an overtake to the longest legal prefix within the unweighted winner's estimated remaining work divided by the GPU count. Yield if no prefix fits. |
| LP-Full | Also reserve the next dispatch for a displaced job that has yet to start. Use a short first block for a cold reservation and defer extra GPUs until ordinary feedback arrives when other jobs can run. |

The [scheduler](src/scheduler.py) sees submitted frame IDs, permitted OLD timings, development priors and completed observations. The [discrete-event simulator](src/simulator.py) holds the NEW execution traces. For each block it charges process preparation and one first-call premium, removing that premium from the original trace first. It handles completions before tied arrivals, then dispatches to physically idle GPUs in ascending GPU order. Block forecasts use snapshots saved at dispatch. The block's first frame updates overhead estimates. Subsequent frames also update the runtime predictor.

The full run checks [14 rows of Table 5](expected/table5.csv) and the [reported pooled comparisons](expected/table5_pooled.csv). At weight 2, LP-Full reduces mean JCT relative to H0-SRPT by **5.24%** across the 160 matched runs. Of these, 138 improve mean JCT and 125 also improve provider JCT relative to H1. The quick subset has a different average and writes to `outputs/scheduling_quick/`.

| File under `outputs/scheduling/` | Contents |
| --- | --- |
| `table5.csv` | Results by load, policy and weight. P95 is the within-run nearest rank. Stall excludes the wait before first dispatch. |
| `pooled.csv` | Equal-weight averages over both loads and counts of positive gains |
| `runs.csv` | 1,120 comparisons with the matched H0 mean, GPU busy time and block count |
| `jobs.csv` | Per-job arrivals, first dispatch, completion, wait, stall and JCT in seconds |
| `example_blocks.csv` | Dispatch decisions for Singularity B at high load, repeat 1, LP-Full at weight 2. The budget applies only to overtakes and uses predicted occupancy. |

Provider gain uses H1 as its baseline. For positive provider gains, `gamma` is the total extra JCT of jobs without history divided by the total JCT saved by providers, both relative to H1. The summary reports its median over defined values.

### Replay one queue

Run this example inside `paper/` to inspect a single dispatch and the resulting mean JCT in minutes.

```python
from experiments.scheduling import arrivals, queues
from src.scheduler import Config
from src.simulator import load_traces, simulate

level, name, roster = next(queues())
batch = arrivals(level, name, roster, repeat=1)
result = simulate(load_traces(), batch, Config("LP-Full", weight=2, gpus=5))
print(result.blocks[0].dispatch)
print(round(result.mean_jct_s / 60, 2))  # 40.34
```

## Citation and licensing

Cite [RenderTimePairs v1.0.0](https://doi.org/10.5281/zenodo.25240203) for the measurements and include the Git commit used for the paper code. The [MIT License](LICENSE) applies to this implementation and its documentation. The [dataset license](../LICENSE) remains CC BY 4.0.
