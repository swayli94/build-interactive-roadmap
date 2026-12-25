#!/usr/bin/env python3
"""Run Archify workflow validation, delivery, and browser checks portably."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Sequence


def resolve_cli(explicit: str | None) -> Path:
    candidates: list[str] = []
    if explicit:
        candidates.append(explicit)
    if os.environ.get("ARCHIFY_CLI"):
        candidates.append(os.environ["ARCHIFY_CLI"])

    for raw in candidates:
        path = Path(raw).expanduser()
        if path.is_file():
            return path.resolve()
        found = shutil.which(raw)
        if found:
            return Path(found).resolve()

    found = shutil.which("archify")
    if found:
        return Path(found).resolve()

    archify_home = os.environ.get("ARCHIFY_HOME")
    if archify_home:
        path = Path(archify_home).expanduser() / "bin" / "archify.mjs"
        if path.is_file():
            return path.resolve()

    raise RuntimeError(
        "Archify CLI not found. Enable Archify, pass --cli, set ARCHIFY_CLI "
        "to bin/archify.mjs, or set ARCHIFY_HOME to its package directory."
    )


def cli_prefix(cli: Path) -> list[str]:
    if cli.suffix.lower() == ".mjs":
        node = shutil.which("node")
        if not node:
            raise RuntimeError("Node.js 18+ is required to run archify.mjs.")
        return [node, str(cli)]
    if os.name == "nt" and cli.suffix.lower() in {".cmd", ".bat"}:
        return [os.environ.get("COMSPEC", "cmd.exe"), "/c", str(cli)]
    return [str(cli)]


def run_step(command: Sequence[str], chrome: str | None) -> int:
    env = os.environ.copy()
    if chrome:
        env["ARCHIFY_CHROME"] = chrome
    result = subprocess.run(
        list(command),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        check=False,
    )
    if result.stdout:
        print(result.stdout, end="" if result.stdout.endswith("\n") else "\n")
    return result.returncode


def validate(prefix: Sequence[str], spec: Path, quality: str, chrome: str | None) -> int:
    return run_step(
        [*prefix, "validate", "workflow", str(spec), "--quality", quality, "--json"],
        chrome,
    )


def deliver(
    prefix: Sequence[str], spec: Path, output: Path, quality: str, chrome: str | None
) -> int:
    return run_step(
        [
            *prefix,
            "deliver",
            "workflow",
            str(spec),
            str(output),
            "--quality",
            quality,
            "--json",
        ],
        chrome,
    )


def visual_check(prefix: Sequence[str], output: Path, chrome: str | None) -> int:
    return run_step([*prefix, "visual-check", str(output), "--json"], chrome)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Validate and render a flowchart-style roadmap with Archify."
    )
    parser.add_argument(
        "command", choices=("validate", "deliver", "visual-check", "all")
    )
    parser.add_argument("input", type=Path, help="Workflow JSON, or HTML for visual-check")
    parser.add_argument("output", nargs="?", type=Path, help="Output HTML for deliver/all")
    parser.add_argument("--cli", help="Archify executable or bin/archify.mjs")
    parser.add_argument("--chrome", help="Chrome executable for visual-check")
    parser.add_argument("--quality", default="showcase", choices=("standard", "showcase"))
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.command in {"deliver", "all"} and not args.output:
        print("error: deliver/all requires an output HTML path", file=sys.stderr)
        return 2

    try:
        prefix = cli_prefix(resolve_cli(args.cli))
        spec = args.input.expanduser().resolve()
        output = args.output.expanduser().resolve() if args.output else None

        if args.command == "validate":
            return validate(prefix, spec, args.quality, args.chrome)
        if args.command == "deliver":
            return deliver(prefix, spec, output, args.quality, args.chrome)
        if args.command == "visual-check":
            return visual_check(prefix, spec, args.chrome)

        code = validate(prefix, spec, args.quality, args.chrome)
        if code:
            return code
        code = deliver(prefix, spec, output, args.quality, args.chrome)
        if code:
            return code
        return visual_check(prefix, output, args.chrome)
    except (OSError, RuntimeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
