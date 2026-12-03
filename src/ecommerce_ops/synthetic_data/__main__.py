"""Command-line entry point for the synthetic source-data generator."""

from __future__ import annotations

import argparse
import logging
from datetime import date
from pathlib import Path

from .config import GeneratorConfig
from .generator import SyntheticDataGenerator


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate resumable synthetic source data.")
    parser.add_argument("--config", required=True, type=Path, help="Path to generator JSON config")
    parser.add_argument(
        "--target-date",
        required=True,
        type=date.fromisoformat,
        help="Inclusive Europe/Warsaw target date (YYYY-MM-DD)",
    )
    parser.add_argument("--seed", type=int, help="Override the configured random seed")
    parser.add_argument("--output-dir", type=Path, help="Override the configured output directory")
    parser.add_argument("--verbose", action="store_true", help="Log each completed batch")
    args = parser.parse_args()
    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING,
        format="%(asctime)s %(levelname)s %(message)s",
    )

    config = GeneratorConfig.model_validate_json(args.config.read_text(encoding="utf-8"))
    updates = {}
    if args.seed is not None:
        updates["seed"] = args.seed
    if args.output_dir is not None:
        updates["output_dir"] = args.output_dir
    if updates:
        config = config.model_copy(update=updates)

    generator = SyntheticDataGenerator(config)
    batch_paths = generator.run(args.target_date)
    for path in batch_paths:
        logging.info("Completed generation batch %s", path)
    logging.info("Generated %d daily batch(es)", len(batch_paths))


if __name__ == "__main__":
    main()
