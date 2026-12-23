# Cross-revision runtime prediction

[中文说明](README.zh-CN.md) · [Dataset](../README.md) · [Predictor](src/predictor.py) · [Table 3 reference values](expected/table3.csv)

This directory contains the offline prediction experiments in Section 7.2 of *Limited-Priority Scheduling with Cross-Revision Runtime Prediction for Shared GPU Rendering Clusters*. It covers Full, Simplified and nine baselines. The experiments run on CPU using the CSV files in this repository. You can skip the image archive, Blender and GPU setup.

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

## Protocol and outputs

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

The two files in [expected/](expected/) contain rounded manuscript values used only for validation. Generated results and local environments are ignored by Git.

## Citation and licensing

Cite [RenderTimePairs v1.0.0](https://doi.org/10.5281/zenodo.25240203) for the measurements and include the Git commit used for the prediction code. The [MIT License](LICENSE) applies to this implementation and its documentation. The [dataset license](../LICENSE) remains CC BY 4.0.
