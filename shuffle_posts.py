from __future__ import annotations

import argparse
import json
import logging
import random
import shutil
import sys
from datetime import datetime
from pathlib import Path
from typing import List

DEFAULT_TARGET_DIR = Path("data")
DEFAULT_OUTPUT_FILE = Path("data/posts.json")
DEFAULT_ARCHIVE_DIR = Path("archive")
SUPPORTED_SUFFIXES = {".json"}


def resolve_relative(base: Path, target: Path) -> Path:
    return target if target.is_absolute() else (base / target)


def find_json_files(target_dir: Path, archive_dir: Path) -> list[Path]:
    files: List[Path] = []
    archive_dir = archive_dir.resolve()
    for path in target_dir.rglob("*.json"):
        if archive_dir in path.resolve().parents:
            continue
        if not path.is_file():
            continue
        if path.suffix.lower() not in SUPPORTED_SUFFIXES:
            continue
        files.append(path.resolve())
    return sorted(files)


def load_posts(path: Path) -> list:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        logging.warning("Skipping %s (invalid JSON: %s)", path, exc)
        return []
    except OSError as exc:
        logging.warning("Skipping %s (could not read: %s)", path, exc)
        return []

    if not isinstance(data, list):
        logging.warning("Skipping %s (root JSON is not a list)", path)
        return []
    return data


def ensure_unique_archive_dir(base: Path) -> Path:
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    candidate = base / timestamp
    counter = 1
    while candidate.exists():
        candidate = base / f"{timestamp}_{counter}"  # avoid collisions when run quickly
        counter += 1
    candidate.mkdir(parents=True, exist_ok=False)
    return candidate


def move_to_archive(paths: list[Path], target_root: Path, archive_root: Path) -> None:
    archive_run_dir = ensure_unique_archive_dir(archive_root)
    for src in paths:
        try:
            relative = src.relative_to(target_root)
        except ValueError:
            relative = Path(src.name)
        destination = archive_run_dir / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(destination))
        logging.debug("Moved %s -> %s", src, destination)
    logging.info("Archived %d files to %s", len(paths), archive_run_dir)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Shuffle posts from JSON files and consolidate into a single file."
    )
    parser.add_argument(
        "target",
        type=Path,
        nargs="?",
        default=DEFAULT_TARGET_DIR,
        help="Directory containing JSON files (default: data)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT_FILE,
        help="Output JSON file path (default: data/posts.json)",
    )
    parser.add_argument(
        "--archive-dir",
        type=Path,
        default=DEFAULT_ARCHIVE_DIR,
        help="Directory to move processed files into (default: data/archive)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview actions without writing output or moving files.",
    )
    parser.add_argument(
        "--seed",
        type=int,
        help="Seed for the random number generator to get reproducible shuffles.",
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"],
        help="Logging level (default: INFO)",
    )

    args = parser.parse_args(argv)

    logging.basicConfig(
        level=getattr(logging, args.log_level.upper()),
        format="%(levelname)s: %(message)s",
    )

    target_dir = args.target.resolve()
    output_path = resolve_relative(Path.cwd(), args.output).resolve()
    archive_dir = resolve_relative(target_dir, args.archive_dir).resolve()

    if args.seed is not None:
        random.seed(args.seed)
        logging.debug("Random seed set to %s", args.seed)

    if not target_dir.exists():
        logging.error("Target directory does not exist: %s", target_dir)
        return 1

    json_files = find_json_files(target_dir, archive_dir)
    if not json_files:
        logging.warning("No JSON files found under %s", target_dir)
        return 0

    logging.info("Found %d JSON files", len(json_files))

    aggregated: list = []
    processed_files: list[Path] = []

    for path in json_files:
        posts = load_posts(path)
        if posts:
            logging.debug("Loaded %d posts from %s", len(posts), path)
        else:
            logging.debug("No posts loaded from %s", path)
        aggregated.extend(posts)
        processed_files.append(path)

    if not aggregated:
        logging.warning("No posts found in the provided files.")
    else:
        random.shuffle(aggregated)
        logging.info("Shuffled %d posts", len(aggregated))

    if args.dry_run:
        logging.info("Dry run enabled; no files were modified.")
        return 0

    archive_dir.mkdir(parents=True, exist_ok=True)
    move_to_archive(processed_files, target_dir, archive_dir)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as handle:
        json.dump(aggregated, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    logging.info("Wrote consolidated posts to %s", output_path)

    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
