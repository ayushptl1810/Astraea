"""USP 1 CLI for writing evidence JSON and Markdown."""

import argparse
import json
import os

from backend.pipeline.evidence.render import to_markdown
from backend.pipeline.evidence.report import build


def run(
    incident_dir,
    out_dir,
    forecast_dir=None,
    tracking_db=None,
    is_synthetic=False,
) -> dict:
    model = build(
        incident_dir,
        forecast_dir=forecast_dir,
        tracking_db=tracking_db,
        is_synthetic=is_synthetic,
    )
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "evidence.json"), "w") as file:
        json.dump(model, file, indent=2)
    with open(os.path.join(out_dir, "evidence.md"), "w") as file:
        file.write(to_markdown(model))
    return model


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("incident_dir")
    parser.add_argument("out_dir")
    parser.add_argument("--forecast-dir")
    parser.add_argument("--tracking-db")
    parser.add_argument("--synthetic", action="store_true")
    args = parser.parse_args()
    run(
        args.incident_dir,
        args.out_dir,
        forecast_dir=args.forecast_dir,
        tracking_db=args.tracking_db,
        is_synthetic=args.synthetic,
    )
    print(f"-> {args.out_dir}/evidence.md")
