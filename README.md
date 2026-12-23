# RenderTimePairs

[中文说明](README.zh-CN.md) · [Zenodo dataset](https://doi.org/10.5281/zenodo.25240203) · [Download repository ZIP](https://github.com/xiuleitan/RenderTimePairs/archive/refs/heads/main.zip) · [Frame timings](frames.csv) · [Python example](examples/compare.py) · [Data dictionary](DATA_DICTIONARY.md) · [Cite](#citation)

[![Zenodo DOI 10.5281/zenodo.25240203](https://zenodo.org/badge/DOI/10.5281/zenodo.25240203.svg)](https://doi.org/10.5281/zenodo.25240203) [![Data license CC BY 4.0](https://img.shields.io/badge/Data-CC%20BY%204.0-14765f)](LICENSE) [![Citation File Format 1.2.0](https://img.shields.io/badge/Citation-CFF%201.2.0-216493)](CITATION.cff)

**Paper code** · [Reproduction guide](paper/README.md) · [Predictor](paper/src/predictor.py) · [Scheduler](paper/src/scheduler.py) · [Simulator](paper/src/simulator.py) · [Five-node measurements](paper/prototype/README.md)

This repository accompanies *Limited-Priority Scheduling with Cross-Revision Runtime Prediction for Shared GPU Rendering Clusters*. Use the included traces to reproduce prediction, scheduling, ablation and scaling results, regenerate the empirical figures and audit the five-node measurements on CPU.

![119 revision pairs, 238 runs, 22,319 frame measurements](figures/summary.svg)

**Per-frame rendering times across Blender shot revisions**

How much can a previous render tell us about the next one? RenderTimePairs contains **22,319 frame measurements** from **119 pairs of shot revisions**. We rendered two historical revisions of each shot from Blender Studio’s [Charge](https://studio.blender.org/projects/charge/) and [Singularity](https://studio.blender.org/projects/singularity/). Each pair ran on the same physical NVIDIA RTX A6000 GPU. The four CSV files contain the complete primary timing dataset and can be used without Blender.

## One shot, two revisions

| Reference · r3205 | Target · r3206 |
| :---: | :---: |
| ![Reference render of Charge shot 070_0080 at frame 101](figures/D04-old-r3205-f0101.jpg) | ![Target render of the same shot at frame 101](figures/D04-new-r3206-f0101.jpg) |
| Frame 101 · **649.94 s** | Frame 101 · **193.74 s** |

For *Charge* pair `D04`, the target finished the first frame faster. Across the next 51 frames, the pattern reversed. Mean wall time rose from **86.53 s to 163.86 s** per frame. The first frame is flagged in the data so you can study startup effects separately.

![Measured wall times by frame for D04 and S-D08. The new revision is slower after the first frame in D04 and generally faster in S-D08.](figures/traces.svg)

Both plots include the first frame. The axes use different scales. The two examples illustrate variation across shots. Several production settings can change between revisions, so these observations do not isolate the effect of a single edit.

## Download and use the data

| File | Rows | Contents |
| --- | ---: | --- |
| [pairs.csv](pairs.csv) | 119 | Production, sequence, shot, SVN revisions, split, frame overlap and change annotations |
| [runs.csv](runs.csv) | 238 | One primary run per revision, including startup, scene loading, render settings and hardware |
| [frames.csv](frames.csv) | 22,319 | Frame number, order, first-frame flag, timings, output size and completion status |
| [exclusions.csv](exclusions.csv) | 6 | Candidate pairs excluded from the primary dataset and their reasons |

[Download the repository ZIP](https://github.com/xiuleitan/RenderTimePairs/archive/refs/heads/main.zip) and extract it. Run the following commands from the extracted directory. The [comparison script](examples/compare.py) uses only the Python 3 standard library.

```sh
python3 examples/compare.py D04
python3 examples/compare.py S-D08 --metric render_call_s
python3 examples/compare.py S-D17 --csv > aligned.csv
```

The generated `aligned.csv` is ignored by Git. The last command aligns the two runs by frame number and leaves unmatched measurements blank. To reproduce the chart, run `python3 examples/plot_examples.py`. To check the four CSV files against [SHA256SUMS](SHA256SUMS), run `shasum -a 256 -c SHA256SUMS` on macOS or `sha256sum -c SHA256SUMS` on Linux.

## Matching frames

Read the tables as UTF-8 and keep shot codes as strings. Join `frames.csv` to `runs.csv` on `(pair_id, role, revision)`. The roles `old` and `new` follow revision history regardless of execution order. Compare revisions by `(pair_id, frame)`.

**Six pairs have different frame ranges.** In `S-D17`, both revisions contain 625 frames, but the reference spans 101–725 and the target spans 1–625. Only 525 frame numbers overlap. Across all pairs, 11,031 positions match by number, with 121 reference-only and 136 target-only measurements. Matching numbers do not establish identical visual content.

For comparisons on common non-first frames, exclude the first frame of each process before taking the intersection. Keep all target frames for full-job replay.

## Timing definitions

| Field | Interpretation |
| --- | --- |
| `frame_set_s` | Time to switch to the requested frame |
| `render_call_s` | Blender render call, including applicable compositing and output |
| `frame_wall_s` | Elapsed time from before frame setup through the return of the render call. It already includes setup and the render call. |
| `metadata_s` | Metadata collection after the timed frame |
| `preparation_s` | Interval from the run supervisor's recorded start to the first frame's start, including `load_s` for scene loading |
| `blender_process_wall_s` and `job_wall_s` | Duration of the Blender process and the overall collection run, respectively |

All durations are in seconds. Frame order starts at zero. The raw traces preserve first-frame costs. The sum of `frame_wall_s` is about **1,455.71 hours** across the 238 runs. It excludes preparation, validation, transfers and queueing outside individual frame measurements. For the total duration of the 238 collection runs, sum `job_wall_s` in `runs.csv` instead (**1,458.94 hours**).

The [run table](runs.csv) also reports the configured sample setting, validated image count and a warning flag. `frames_jsonl_sha256` identifies the source timing file for a run. Collection warnings can reflect resource or layer differences. A decodable image can still contain missing assets or dark regions.

<details>
<summary>How to account for startup when replaying contiguous blocks</summary>

In the scheduling approximation, let `C[i]` be the measured `render_call_s` at process order `i`. Estimate the first-call premium as `max(0, C[0] - C[1])`. Subtract that premium once from the original first frame's render and wall times. Charge the premium plus `preparation_s` once per simulated block. For a single block spanning the whole run, this recovers `preparation_s + sum(frame_wall_s)`. This is a replay assumption. The CSV values are unadjusted.

</details>

## Splits and evaluation

| Split | Charge pairs | Singularity pairs | Runs | Frame records |
| --- | ---: | ---: | ---: | ---: |
| Development | 29 | 17 | 92 | 7,999 |
| Test | 34 | 39 | 146 | 14,320 |
| **Total** | **63** | **56** | **238** | **22,319** |

- **Selection.** Of 125 candidates, four development and two test pairs were excluded. Two development pairs were stopped manually for long frame times. The test stopping rule used a cumulative mean above 1,800 s after at least five completed frames on either side, including its first frame. Partial runs, smoke tests and additional repetitions are excluded.
- **Cohorts.** The test split contains 56 earlier pairs, 11 with no registered run when a later evaluation protocol was fixed, and 6 already in flight. Only the 11 formed the primary prospective subset for that protocol. Subsequent analyses of all 73 reused previously seen data.
- **Independence.** Development and test shots are disjoint. Sequences, assets and dependencies may be shared. Frames from the same run are correlated.
- **Online replay.** Expose only the target frame list, permitted reference history and target feedback available after completion. Keep unobserved target times and source-change annotations out of the online policy. Job arrivals, scheduling policies and simulator settings are separate inputs to a queueing experiment.

## Citation

Tan, X., Ding, G., Wu, J., & Huang, T. (2026). *RenderTimePairs — Per-Frame Rendering Times Across Blender Shot Revisions* (Version 1.0.0) [Data set]. Zenodo. [https://doi.org/10.5281/zenodo.25240203](https://doi.org/10.5281/zenodo.25240203)

[Export BibTeX](https://zenodo.org/records/25240203/export/bibtex) · [GitHub citation file](CITATION.cff)

Cite the version DOI above when using these measurements. When using the paper code or example scripts, include the Git commit you ran.

## Zenodo archive

[Version 1.0.0 on Zenodo](https://zenodo.org/records/25240203) was published on December 15, 2026. Only the first download is needed for timing analysis.

| Archive | Contents |
| --- | --- |
| [RenderTimePairs.zip](https://zenodo.org/records/25240203/files/RenderTimePairs.zip?download=1) | Four CSV files, an English guide and checksums. The CSV files are byte-for-byte identical to those in this repository. |
| [RenderTimePairs-images.zip](https://zenodo.org/records/25240203/files/RenderTimePairs-images.zip?download=1) | Optional images, one per run (238 in total), with a frame index, attribution and checksums. |

Each version has its own DOI. To find the latest release, follow the [all-versions DOI](https://doi.org/10.5281/zenodo.25240202).

GitHub also hosts the Python examples, paper code and separate [Mix-10 measurements](paper/prototype/README.md). The Zenodo DOI identifies the two dataset archives above. The original Blender scenes, full rendered sequences, private logs and scheduling experiments are outside the scope of this dataset.

## License and attribution

The four CSV files, original dataset documentation and charts are licensed under [Creative Commons Attribution 4.0 International (CC BY 4.0)](LICENSE). You may share and adapt this material, including for commercial use. Credit the creators, link to the [license](https://creativecommons.org/licenses/by/4.0/), indicate changes and retain applicable notices. This data license excludes Python code and third-party material.

The code and documentation under `paper/` use the [MIT License](paper/LICENSE).

### Blender Studio artwork

*Charge* and *Singularity* — Blender Studio, (CC) Blender Foundation | [studio.blender.org](https://studio.blender.org/).

The two JPEGs show frame 101 of *Charge* shot `070_0080`, rendered from historical revisions with embedded metadata removed. Source artwork and derived images remain subject to the applicable asset notices. See [Blender Studio’s reuse guidance](https://studio.blender.org/remixing/) and the [Singularity license](https://studio.blender.org/projects/singularity/pages/licensing/). Logos, trademarks and other third-party material may have separate terms.
