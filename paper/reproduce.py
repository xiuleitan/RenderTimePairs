"""Run a single RenderTimePairs experiment or reproduce the full paper results."""

import argparse
import importlib
import os
from pathlib import Path

PAPER = Path(__file__).resolve().parent
EXPERIMENTS = (
    "dataset",
    "prediction",
    "bridge",
    "coverage",
    "scheduling",
    "individual",
    "ablation",
    "scalability",
    "prototype",
    "timing",
    "sensitivity",
)
PLOTS = ("bridge", "individual", "ablation", "scalability")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    select = parser.add_mutually_exclusive_group()
    select.add_argument("--experiment", choices=EXPERIMENTS, default="prediction")
    select.add_argument(
        "--all", action="store_true", help="run all experiments, including the extended grid"
    )
    parser.add_argument(
        "--quick", action="store_true", help="use reduced samples and separate output directories"
    )
    parser.add_argument(
        "--workers", type=int, default=1, help="parallel CPU processes for independent replay tasks"
    )
    args = parser.parse_args()
    if args.workers < 1:
        parser.error("--workers must be at least one")
    for variable in (
        "OMP_NUM_THREADS",
        "OPENBLAS_NUM_THREADS",
        "MKL_NUM_THREADS",
        "VECLIB_MAXIMUM_THREADS",
    ):
        os.environ[variable] = "1"
    for name in EXPERIMENTS if args.all else (args.experiment,):
        print(f"Running {name}", flush=True)
        module = importlib.import_module("experiments." + name)
        if name in ("prediction", "scheduling"):
            module.run(quick=args.quick)
            continue
        out = PAPER / "outputs" / (name + "_quick" if args.quick else name)
        module.run(out, args.quick, args.workers)
        if name in PLOTS and not args.quick:
            from experiments import figures

            getattr(figures, name)(out)
        print(f"Wrote results to {out}", flush=True)


if __name__ == "__main__":
    main()
