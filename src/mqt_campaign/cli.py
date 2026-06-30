"""Command-line interface."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from .campaign import execute_campaign, print_json
from .config import ConfigError, make_config
from .defaults import (
    DEFAULT_ALGORITHMS,
    DEFAULT_BACKENDS,
    DEFAULT_SEEDS,
    DEFAULT_SHOTS,
    DEFAULT_SIZES,
)


def default_campaign_id() -> str:
    return "mqtbench_" + datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")


class JsonArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        raise ConfigError(f"Invalid arguments: {message}")


def build_parser() -> argparse.ArgumentParser:
    parser = JsonArgumentParser(description="Run MQT Bench x Qiskit backend campaigns.")
    parser.add_argument("--campaign-id", default=default_campaign_id())
    parser.add_argument("--output-dir", default=None, help="Campaign output directory.")
    parser.add_argument(
        "--algorithms",
        default=None,
        help=f"Comma-separated algorithms. Default: {','.join(DEFAULT_ALGORITHMS)}",
    )
    parser.add_argument(
        "--sizes",
        default=None,
        help=f"Comma-separated sizes/ranges, e.g. 4-13 or 4,8,13. Default: {DEFAULT_SIZES[0]}-{DEFAULT_SIZES[-1]}",
    )
    parser.add_argument(
        "--backends",
        default=None,
        help=f"Comma-separated backends. Default: {','.join(DEFAULT_BACKENDS)}",
    )
    parser.add_argument(
        "--seeds",
        default=None,
        help=f"Comma-separated seeds/ranges. Default: {','.join(map(str, DEFAULT_SEEDS))}",
    )
    parser.add_argument("--shots", type=int, default=DEFAULT_SHOTS, help="Shots per run. Default: 100000.")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--aer-threads-per-worker", type=int, default=1)
    parser.add_argument("--optimization-level", type=int, default=1, choices=[0, 1, 2, 3])
    parser.add_argument("--flush-every", type=int, default=50)
    parser.add_argument("--max-in-flight-multiplier", type=int, default=4)
    parser.add_argument("--campaign-shuffle-seed", type=int, default=0)
    parser.add_argument("--dry-run", action="store_true", help="Build manifest and task list, but do not run simulations.")
    parser.add_argument("--no-store-shot-outcomes", action="store_true", help="Do not persist per-shot outcomes.")
    parser.add_argument("--no-resume", action="store_true", help="Do not skip completed run IDs.")
    parser.add_argument("--debug", action="store_true")
    parser.add_argument("--print-defaults", action="store_true", help="Print default algorithms, sizes, backends, seeds.")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
        if args.print_defaults:
            print_json(
                {
                    "algorithms": DEFAULT_ALGORITHMS,
                    "sizes": DEFAULT_SIZES,
                    "backends": DEFAULT_BACKENDS,
                    "seeds": DEFAULT_SEEDS,
                    "shots": DEFAULT_SHOTS,
                }
            )
            return 0

        output_dir = args.output_dir or str(Path("campaigns") / args.campaign_id)
        config = make_config(
            campaign_id=args.campaign_id,
            output_dir=output_dir,
            algorithms=args.algorithms,
            sizes=args.sizes,
            backends=args.backends,
            seeds=args.seeds,
            shots=args.shots,
            optimization_level=args.optimization_level,
            workers=args.workers,
            aer_threads_per_worker=args.aer_threads_per_worker,
            max_in_flight_multiplier=args.max_in_flight_multiplier,
            flush_every=args.flush_every,
            store_shot_outcomes=not args.no_store_shot_outcomes,
            dry_run=args.dry_run,
            campaign_shuffle_seed=args.campaign_shuffle_seed,
            resume=not args.no_resume,
            debug=args.debug,
        )
        result = execute_campaign(config)
        print_json(result)
        return 0 if result.get("success") else 1
    except BaseException as exc:
        payload = {"success": False, "error": str(exc), "type": exc.__class__.__name__}
        if "args" in locals() and getattr(args, "debug", False):
            import traceback

            payload["traceback"] = traceback.format_exc()
        print(json.dumps(payload, indent=2, sort_keys=True), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
