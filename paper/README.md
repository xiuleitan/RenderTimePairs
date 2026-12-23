# Cross-revision runtime prediction and limited-priority scheduling

[中文说明](README.zh-CN.md) · [Dataset](../README.md) · [Reproduction guide](#reproduction-guide) · [Predictor](src/predictor.py) · [Scheduler](src/scheduler.py) · [Five-node measurements](prototype/README.md)

This directory accompanies *Limited-Priority Scheduling with Cross-Revision Runtime Prediction for Shared GPU Rendering Clusters*. Run the prediction and scheduling experiments and audit the five-node measurements on CPU using the included CSVs. No image archive, Blender installation or GPU is required for replay.

## Setup

From the root of a clone or an extracted [repository ZIP](https://github.com/xiuleitan/RenderTimePairs/archive/refs/heads/main.zip), run the following in a POSIX shell with Python 3.12.

```sh
cd paper
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
```

On Windows, create the environment with `py -3.12 -m venv .venv` and activate it with `.venv\Scripts\Activate.ps1` in PowerShell. NumPy 2.3.5 is the only external dependency. Once installed, the experiment runs offline.

## Reproduction guide

Use `python reproduce.py --experiment NAME` inside `paper/` for one experiment. For a full run, including the extended checks, use the following command. The worker count limits parallel CPU processes for independent queues. The default is one.

```sh
python reproduce.py --all --workers 4
```

For a smaller check, run `python reproduce.py --all --quick --workers 2`. A quick run uses fewer cases and skips the full Monte Carlo comparisons. It still verifies all four prototype policies. Full outputs are saved under `outputs/NAME/` and kept separate from quick outputs. Repeated runs replace the generated files for that experiment.

| Manuscript | Experiment name | Outputs to inspect |
| --- | --- | --- |
| Table 1, Figs. 1–2 | [dataset](experiments/dataset.py) | `table1.csv`, `job_minutes.csv`, `shared_means.csv`, `figure1.svg`, `figure2.svg` |
| Table 3 | [prediction](experiments/prediction.py) | `table3.csv`, `zero_feedback.csv`, `matched.csv` |
| Fig. 4 | [bridge](experiments/bridge.py) | `figure4.svg`, `figure4.csv`, `bridge_contrasts.csv` |
| Table 4 | [coverage](experiments/coverage.py) | `table4a.csv`, `table4b.csv`, `coverage_runs.csv` |
| Table 5 | [scheduling](experiments/scheduling.py) | `table5.csv`, `pooled.csv`, `example_blocks.csv` |
| Table 6, Fig. 5 | [individual](experiments/individual.py) | `table6a.csv`, `table6b.csv`, `individual_runs.csv`, `figure5.svg` |
| Table 7, Fig. 6 | [ablation](experiments/ablation.py) | `table7.csv`, `contrasts.csv`, `ablation_runs.csv`, `figure6.svg` |
| Table 8, Fig. 7 | [scalability](experiments/scalability.py) | `table8a.csv`, `table8b.csv`, `table8c.csv`, `scaling.csv`, `figure7.svg` |
| Section 7.7, extended workload checks | [sensitivity](experiments/sensitivity.py) | `sensitivity_runs.csv`, `sensitivity.csv`, `sensitivity_paired.csv` |
| Sections 7.3 and 7.7, local timings | [timing](experiments/timing.py) | `timing.csv`, `timing_predictors.csv` |
| Table 9 | [prototype](experiments/prototype.py) | `table9.csv`, `calibrated.csv` and the [measurement guide](prototype/README.md) |

Table 2 lists the settings implemented by these drivers. Figure 3 is the scheduling architecture diagram. The empirical plots are editable SVGs generated from newly computed values. Their typography can vary with locally installed fonts.

### Reading the comparisons

- **Prediction and scheduling.** Figure 4 compares eight predictors with fixed provider eligibility. Only the explicitly selected Oracle-V control reads future provider render-call times. It still estimates startup and wall overhead online. The remaining-work comparison uses contests with multiple eligible jobs. Paired bootstrap intervals keep the two loads for a roster and provider mask together.
- **Individual returns.** Across 35 providers at two loads, vary only the focal job's history and reward. Record the time when it hides history, shares without a reward, and shares with the reward. A delay of at most 0.01 min counts as a tie. Offset is capped separately for each harmed provider.
- **Mechanisms.** [Policy switches](src/rules.py) implement the A and B controls, three aging constants and X1–X5 without the ordinary contention cap. The complete grid includes 6,560 main runs and 1,600 cap checks. In Table 7, the percentages versus H0 and B1 refer to all jobs. The comparison with B2 refers to providers.
- **Mixed queues.** Panel A of Table 8 uses 73 jobs. Panels B and C use 146 submissions with distinct predictor states. C/S times measure jobs in the original non-provider group, even under full sharing. The separate sensitivity run produces 7,060 mixed-queue evaluation records from 6,460 simulations by reusing H0, H100 and B1 runs across masks. The original 6,730-run grid also includes 270 single-project controls. The 780 additional lighter-load simulations are counted separately.
- **Timing.** Local controller and predictor times depend on the machine, Python runtime and instrumentation. The serial benchmark verifies block counts against [the measured reference](expected/serial_timing.csv). Run it on an otherwise idle machine for timing comparisons.

## Reproduce Table 3

```sh
python reproduce.py --experiment prediction
```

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

The files in [expected/](expected/) serve as validation references. See the [Mix-10 rounding note](prototype/README.md) for the FP result. Generated results and local environments are ignored by Git.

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
