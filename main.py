from __future__ import annotations

import argparse
import json
import logging
import os
import random
import sys
import time
from pathlib import Path
from typing import Any, Tuple

import tweepy
from dotenv import load_dotenv

DEFAULT_MIN_DELAY_MINUTES = 60
DEFAULT_MAX_DELAY_MINUTES = 180
DEFAULT_POSTS_FILE = Path("data/posts.json")
RETRY_DELAY_SECONDS = 600  # 10 分
TWEET_CHAR_LIMIT = 280
POST_TEXT_KEYS = ("post", "text", "content", "body", "message")


class ConfigurationError(Exception):
    """Raised when required configuration is missing."""


class PostSourceError(Exception):
    """Raised when posts JSON cannot be loaded correctly."""


def format_duration(seconds: int) -> str:
    hours, remainder = divmod(seconds, 3600)
    minutes, secs = divmod(remainder, 60)
    parts: list[str] = []
    if hours:
        parts.append(f"{hours}h")
    if minutes:
        parts.append(f"{minutes}m")
    if secs or not parts:
        parts.append(f"{secs}s")
    return " ".join(parts)


def load_credentials() -> dict[str, str]:
    load_dotenv()
    keys = {
        "api_key": os.getenv("TWITTER_API_KEY", "").strip(),
        "api_secret": os.getenv("TWITTER_API_SECRET", "").strip(),
        "access_token": os.getenv("TWITTER_ACCESS_TOKEN", "").strip(),
        "access_secret": os.getenv("TWITTER_ACCESS_TOKEN_SECRET", "").strip(),
        "bearer_token": os.getenv("TWITTER_BEARER_TOKEN", "").strip(),
    }
    missing = [name for name, value in keys.items() if name != "bearer_token" and not value]
    if missing:
        raise ConfigurationError(
            "Missing X API credentials: " + ", ".join(missing) + ". "
            "Set them in the .env file (see .env.example)."
        )
    return keys


def initialise_client(credentials: dict[str, str]) -> tweepy.Client:
    client = tweepy.Client(
        bearer_token=credentials.get("bearer_token") or None,
        consumer_key=credentials["api_key"],
        consumer_secret=credentials["api_secret"],
        access_token=credentials["access_token"],
        access_token_secret=credentials["access_secret"],
        wait_on_rate_limit=True,
    )
    return client


def _extract_text_from_mapping(data: dict[str, Any]) -> str:
    for key in POST_TEXT_KEYS:
        value = data.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    # Backwards compatibility: look for first str value
    for value in data.values():
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _normalise_entry(entry: object, index: int) -> Tuple[str, str] | None:
    if isinstance(entry, str):
        text = entry.strip()
    elif isinstance(entry, dict):
        text = _extract_text_from_mapping(entry)
    else:
        logging.warning("Skipping unsupported JSON entry at index %d", index)
        return None

    if not text:
        logging.warning("Skipping empty post at index %d", index)
        return None

    label = f"entry #{index + 1}"

    if len(text) > TWEET_CHAR_LIMIT:
        logging.warning(
            "%s exceeds %d characters; X may reject it.",
            label,
            TWEET_CHAR_LIMIT,
        )
    return label, text


def collect_posts(posts_file: Path) -> list[tuple[str, str]]:
    try:
        raw = posts_file.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise PostSourceError(f"Posts file not found: {posts_file}") from exc

    try:
        data: object = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise PostSourceError(f"Failed to decode JSON in {posts_file}: {exc}") from exc

    if not isinstance(data, list):
        raise PostSourceError(f"Root JSON structure must be a list in {posts_file}")

    posts: list[tuple[str, str]] = []
    for index, entry in enumerate(data):
        normalised = _normalise_entry(entry, index)
        if normalised:
            posts.append(normalised)
    return posts


def post_to_x(client: tweepy.Client, text: str) -> str:
    response = client.create_tweet(text=text)
    data = response.data or {}
    tweet_id = str(data.get("id", ""))
    return tweet_id


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Automated X posting loop")
    parser.add_argument(
        "--posts-file",
        type=Path,
        default=DEFAULT_POSTS_FILE,
        help="Path to JSON file containing posts",
    )
    parser.add_argument(
        "--min-delay",
        type=int,
        default=DEFAULT_MIN_DELAY_MINUTES,
        help="Minimum delay between posts in minutes (default: 60)",
    )
    parser.add_argument(
        "--max-delay",
        type=int,
        default=DEFAULT_MAX_DELAY_MINUTES,
        help="Maximum delay between posts in minutes (default: 180)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print the posts that would be sent without calling the API",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Send just one post then exit",
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"],
        help="Logging level",
    )

    args = parser.parse_args(argv)

    logging.basicConfig(
        level=getattr(logging, args.log_level.upper()),
        format="%(asctime)s [%(levelname)s] %(message)s",
    )

    if args.min_delay <= 0 or args.max_delay <= 0:
        logging.error("Delays must be positive numbers of minutes.")
        return 1
    if args.min_delay > args.max_delay:
        logging.error("Minimum delay cannot be greater than maximum delay.")
        return 1

    posts_file = args.posts_file

    if args.dry_run:
        client = None
    else:
        try:
            credentials = load_credentials()
        except ConfigurationError as exc:
            logging.error(str(exc))
            return 1
        try:
            client = initialise_client(credentials)
        except tweepy.TweepyException as exc:
            logging.error("Failed to initialise X client: %s", exc)
            return 1

    min_delay_seconds = args.min_delay * 60
    max_delay_seconds = args.max_delay * 60

    logging.info("Starting X auto poster. Dry run: %s", args.dry_run)
    if not args.dry_run:
        logging.info(
            "Posting with random delay between %s and %s.",
            format_duration(min_delay_seconds),
            format_duration(max_delay_seconds),
        )

    try:
        while True:
            try:
                posts = collect_posts(posts_file)
            except PostSourceError as exc:
                logging.error(str(exc))
                time.sleep(RETRY_DELAY_SECONDS)
                continue

            if not posts:
                logging.warning(
                    "No posts found in %s. Retrying in %s.",
                    posts_file,
                    format_duration(RETRY_DELAY_SECONDS),
                )
                time.sleep(RETRY_DELAY_SECONDS)
                continue

            random.shuffle(posts)
            for label, text in posts:
                logging.info("Preparing post from %s", label)

                if args.dry_run:
                    logging.info("Dry run: would post -> %s", text)
                else:
                    try:
                        tweet_id = post_to_x(client, text)
                    except tweepy.TweepyException as exc:
                        logging.error("Failed to post %s: %s", label, exc)
                        continue
                    if tweet_id:
                        logging.info("Posted %s (tweet id %s)", label, tweet_id)
                    else:
                        logging.info("Posted %s", label)

                if args.once:
                    logging.info("--once flag set; exiting after this post.")
                    return 0

                delay_seconds = random.randint(min_delay_seconds, max_delay_seconds)
                logging.info(
                    "Sleeping for %s before next post.",
                    format_duration(delay_seconds),
                )
                time.sleep(delay_seconds)

            if args.dry_run:
                logging.info("Dry run complete. Exiting.")
                return 0

    except KeyboardInterrupt:
        logging.info("Stopping on user request (Ctrl+C).")
        return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
