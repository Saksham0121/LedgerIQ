import argparse
import os
from pathlib import Path

from app.data_gen.export import write_samples
from app.data_gen.generate import generate, self_check


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m app.data_gen", description=__doc__)
    parser.add_argument("--employees", type=int, default=50)
    parser.add_argument("--months", type=int, default=12)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument(
        "--out", type=Path, default=Path(os.environ.get("DATA_DIR", "data")) / "synthetic"
    )
    args = parser.parse_args()

    try:
        frames = generate(args.employees, args.months, args.seed)
        rate = self_check(frames)  # nothing is written if the data is unfit
    except ValueError as error:
        parser.error(str(error))

    args.out.mkdir(parents=True, exist_ok=True)
    for name, frame in frames.items():
        frame.write_parquet(args.out / f"{name}.parquet")
        print(f"{name:10} {frame.height:>7} rows")
    write_samples(frames, args.out / "samples", args.seed)
    print(f"anomaly rate {rate:.2%} - written to {args.out}")


if __name__ == "__main__":
    main()
