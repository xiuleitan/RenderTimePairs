# RenderTimePairs data dictionary

[English overview](README.md) · [中文说明](README.zh-CN.md) · [Dataset citation](CITATION.cff) · [Zenodo v1.0.0](https://doi.org/10.5281/zenodo.25240203)

All four CSV files use UTF-8 and a header row. Read identifiers, revision numbers and shot codes as strings to preserve leading zeros. Durations are in seconds. Boolean values are `True` or `False`.

## Table relationships

- One row in [pairs.csv](pairs.csv) identifies one shot and its two revisions. Use `pair_id` as the key. Shot codes alone are not unique across the two films.
- Each pair has two rows in [runs.csv](runs.csv), one for each role. Join [frames.csv](frames.csv) to the corresponding run on `(pair_id, role, revision)`.
- To compare two revisions, match on `(pair_id, frame)` after separating the roles. Joining on `order` would misalign shots whose starting frame changed. The [comparison example](examples/compare.py) retains unmatched frames with a blank on the missing side.
- The six rows in [exclusions.csv](exclusions.csv) describe candidates excluded from the three measurement tables.

## pairs.csv

| Field | Meaning |
| --- | --- |
| `pair_id` | Stable identifier of a revision pair within this dataset. |
| `split` | Shot-level assignment, either `development` (46 pairs) or `test` (73 pairs). |
| `cohort` | Measurement status when the later evaluation protocol was fixed. See the cohort definitions below. |
| `project` | Blender Studio production, either `Charge` or `Singularity`. |
| `sequence`, `shot` | Production sequence and shot code within the project. |
| `old_revision`, `new_revision` | Global SVN revision identifiers for the reference and target versions. |
| `old_frames`, `new_frames` | Number of measured frames in each run, including its first frame. |
| `common_frames` | Count of frame numbers present in both versions. |
| `old_only`, `new_only` | Counts of frame numbers present on just one side. Each side's total equals its unique count plus `common_frames`. |
| `same_gpu` | Whether the two runs used the same physical GPU. True for all 119 pairs. |
| `change_tags` | Candidate selection annotations separated by a vertical bar. Several changes can coexist. These tags do not establish which change caused a timing difference. |

The `development` cohort has 46 pairs. Of the test pairs, `earlier_56` were already available, `inflight_6` were in progress and `prospective_11` had no registered run at protocol freeze. Only the last 11 pairs formed the prospective subset for that protocol. Analyses on all 73 test pairs include previously seen measurements.

## runs.csv

| Field | Meaning |
| --- | --- |
| `pair_id`, `role`, `revision` | Pair, version role (`old` or `new`) and SVN revision. Roles follow revision history, regardless of collection order. |
| `frame_count`, `frame_first`, `frame_last` | Count, first frame number and last frame number. Bounds are inclusive. |
| `preparation_s` | Time from the supervisor's recorded run start to the first frame's start. Includes scene loading. |
| `load_s` | Time spent loading the scene. Do not add it again to `preparation_s`. |
| `blender_process_wall_s` | Elapsed time of the Blender process. |
| `job_wall_s` | Elapsed time of the entire collection run. Simulated queueing and dispatch are separate. |
| `blender_version`, `blender_build`, `engine` | Software version, build identifier and renderer. Charge used Blender 3.5.1 with EEVEE. Singularity used Blender 5.0.1 with Cycles. |
| `gpu_model`, `driver` | GPU model and driver version. |
| `width`, `height` | Output image dimensions in pixels. |
| `configured_samples` | Sample setting in the rendering configuration. Actual per-pixel counts can vary. |
| `output_format` | Original scene output format, which can differ from a preview's file format. |
| `verified_image_count` | Number of outputs that passed the collection checks. This does not guarantee visual completeness. |
| `warnings_recorded` | Whether any collection warning count was positive. |
| `frames_jsonl_sha256` | SHA-256 digest of the original private run log. To verify the distributed CSV files, use [SHA256SUMS](SHA256SUMS). |

## frames.csv

| Field | Meaning |
| --- | --- |
| `pair_id`, `role`, `revision` | Foreign key to the run. |
| `frame` | Original frame number. Together with pair and role it identifies one measurement. |
| `order` | Zero-based order of execution within this run. |
| `first_frame_in_process` | Marks the first frame after process startup, where `order` is zero. |
| `frame_set_s` | Time to set the requested frame. |
| `render_call_s` | Time inside the Blender render call, including any compositing and output performed by that call. |
| `frame_wall_s` | Elapsed time from before frame setup until the render call returns. Includes setup and the render call. |
| `metadata_s` | Metadata collection after the timed frame. Excluded from `frame_wall_s`. |
| `output_bytes` | Size in bytes of the primary rendered output. |
| `status` | Frame completion status. Each included measurement has status `OK`. |

The 22,319 frame records include 238 process-first frames. For a comparison of ordinary frames, remove each run's first frame before matching. For full-job replay, preserve all requested target frames. At dispatch time, hide target measurements for unfinished frames and keep evaluation-only metadata out of the scheduler.

## exclusions.csv

| Field | Meaning |
| --- | --- |
| `pair_id`, `split`, `project`, `shot` | Candidate identifier, proposed split, production and shot. |
| `old_revision`, `new_revision` | Candidate reference and target SVN revisions. |
| `reason` | Reason the pair was omitted, using one of the codes below. |

| Code | Interpretation | Pairs |
| --- | --- | ---: |
| `long_frames_manual_stop` | Collection stopped manually because of long frame times. | 2 |
| `long_frames_policy_stop` | Test collection stopped after at least five frames when mean frame wall time exceeded 1,800 seconds, including the first frame. | 1 |
| `missing_camera` | No usable camera. | 1 |
| `missing_camera_and_incompatible_device` | Missing camera and incompatible device. | 1 |
| `unresolved_video_vs_png_output_protocol` | Unresolved mismatch between video and PNG output protocols. | 1 |

## Optional image index

The [companion image archive](https://zenodo.org/records/25240203/files/RenderTimePairs-images.zip?download=1) contains its own `samples.csv` and 238 examples. Match a sample to a timing row using `(pair_id, role, revision, frame)`. The sample's `file` is a relative path, `kind` indicates a primary PNG or a preview, and `bytes` and `sha256` describe the distributed copy. The four timing tables are sufficient for timing analysis without downloading the images.
