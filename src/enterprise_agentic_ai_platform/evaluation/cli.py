"""Validate a corpus, seed local indexes and evaluate retrieval."""

import argparse
import sys
from pathlib import Path

from .adapters import FixtureRetriever
from .baseline import compare, read_report, snapshot
from .dataset import configuration, load_dataset
from .models import MODES, EvaluationConfiguration, RegressionResult
from .reporter import write_report
from .runner import run


def status(result: RegressionResult) -> int:
    print("PASS" if result.passed else "FAIL " + ", ".join(result.failures))
    return int(not result.passed)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name, help_text in {
        "validate": "Check queries, grades and ownership",
        "seed": "Ingest and index isolated demo corpus",
        "run": "Score retrieval and write reports",
        "baseline": "Snapshot a passing report",
        "compare": "Check gates against a snapshot",
    }.items():
        p = commands.add_parser(name, help=help_text)
        if name != "baseline":
            p.add_argument(
                "--config", type=Path, default=Path("configs/evaluation.yaml")
            )
        if name == "validate":
            p.add_argument("--dataset", type=Path)
        if name == "run":
            p.add_argument("--engine", choices=["fixture", "live"])
            p.add_argument(
                "--mode", choices=[*MODES, "all"], help="Override configured strategies"
            )
            p.add_argument("--output", type=Path, help="Report directory")
        if name in ("baseline", "compare"):
            p.add_argument("--report", type=Path, required=True)
            p.add_argument(
                "--output" if name == "baseline" else "--baseline",
                type=Path,
                required=True,
            )
    args = parser.parse_args(argv)
    try:
        if args.command == "baseline":
            snapshot(read_report(args.report), args.output)
            return 0
        c = configuration(args.config)
        if args.command == "compare":
            report = read_report(args.report)
            return status(
                compare(
                    report,
                    c.thresholds,
                    report.engine == "live" and c.live_latency_gate,
                    read_report(args.baseline),
                )
            )
        if args.command == "validate" and args.dataset:
            c.dataset = args.dataset
        data = load_dataset(c)
        if args.command == "validate":
            print(
                f"Valid {len(data.queries)} queries and {len(data.documents)} documents"
            )
            return 0
        if args.command == "seed":
            from ..core.config import Settings
            from .live import seed

            print(seed(data, Settings()))
            return 0
        options = c.model_dump()
        if args.mode:
            options["modes"] = list(MODES) if args.mode == "all" else [args.mode]
        if args.engine:
            options["engine"] = args.engine
        c = EvaluationConfiguration.model_validate(options)
        if c.engine == "fixture":
            report = run(
                data,
                c,
                FixtureRetriever(data.documents),
                {"fixture": "token-overlap-v1"},
            )
        else:
            from ..core.config import Settings
            from .live import identifiers, live_adapter

            settings = Settings()
            with live_adapter(data, c, settings) as adapter:
                report = run(data, c, adapter, identifiers(settings))
        output = args.output or c.output / c.engine
        write_report(report, output)
        print(c.engine, output)
        return status(report.regression)
    except FileNotFoundError as exc:
        print(f"Missing file {exc.filename}", file=sys.stderr)
        return 2
    except ValueError as exc:
        from pydantic import ValidationError

        if isinstance(exc, ValidationError):
            for error in exc.errors(include_input=False):
                print(error["loc"], error["msg"], file=sys.stderr)
        elif str(exc).startswith(
            (
                "Invalid Document at line",
                "Invalid EvaluationQuery at line",
                "Run seed first",
                "Cannot promote",
                "Incomplete report",
            )
        ):
            print(str(exc), file=sys.stderr)
        else:
            print(f"{args.command} failed validation", file=sys.stderr)
        return 2
    except Exception as exc:
        print(
            f"{args.command} failed ({type(exc).__name__}). "
            "Check input files, configuration and live seed.",
            file=sys.stderr,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
