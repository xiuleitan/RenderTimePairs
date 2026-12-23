"""Command-line entry point for RenderTimePairs prediction and scheduling experiments."""

import argparse
import os


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--experiment", choices=["prediction", "scheduling"], default="prediction")
    parser.add_argument(
        "--quick",
        action="store_true",
        help="use one draw per development pair or one provider roster per queue",
    )
    args = parser.parse_args()
    for variable in (
        "OMP_NUM_THREADS",
        "OPENBLAS_NUM_THREADS",
        "MKL_NUM_THREADS",
        "VECLIB_MAXIMUM_THREADS",
    ):
        os.environ[variable] = "1"
    if args.experiment == "scheduling":
        from experiments.scheduling import run
    else:
        from experiments.prediction import run

    run(quick=args.quick)


if __name__ == "__main__":
    main()
