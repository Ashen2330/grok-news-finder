#!/usr/bin/env python3
"""Write digest.json from the shared scorer.

Weekday use: run this around 07:30 Asia/Taipei, after the US cash close.
The file is for a bot to read. This script does not post and does not commit.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from newsfinder.digest import build_digest
from newsfinder.pipeline import build_corpus, present, statuses_from_corpus
from newsfinder.prefs import default_prefs


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write digest.json for the top stories.")
    parser.add_argument("--out", default="digest.json", help="Path to write. Default: digest.json")
    args = parser.parse_args(argv)
    prefs = default_prefs()
    corpus = build_corpus(prefs)
    ranked = present(corpus, prefs)
    payload = build_digest(ranked, statuses_from_corpus(corpus))
    destination = Path(args.out)
    destination.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(payload["text"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
