"""Records what an evaluation depends on, so a score cannot quietly come from changed questions or scoring.

    python -m eval.freeze            # fails if anything changed since the freeze
    python -m eval.freeze --write    # freezes the current state; say why in the commit message
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "eval" / "frozen.json"
FILES = (
    "eval/answers.jsonl", "eval/answers_heldout.jsonl", "eval/answers_unseen.jsonl",
    "eval/queries.jsonl", "eval/queries_heldout.jsonl",
    "eval/answer_eval.py", "eval/corpus.py",
    "app/services/constraints.py", "app/services/llm.py",
    "../backend/src/main/resources/db/migration/V2__seed_listings.sql",
)


def current() -> dict[str, str]:
    # Line endings are normalised, so a Windows checkout has the same hashes.
    return {f: hashlib.sha256((ROOT / f).read_bytes().replace(b"\r\n", b"\n")).hexdigest() for f in FILES if (ROOT / f).exists()}


def changed() -> list[str]:
    frozen, now = json.loads(MANIFEST.read_text()), current()
    return [f for f in FILES if frozen.get(f) != now.get(f)]


if __name__ == "__main__":
    if "--write" in sys.argv:
        MANIFEST.write_text(json.dumps(current(), indent=1) + "\n")
        print(f"Froze {len(current())} files.")
    elif files := changed():
        sys.exit(f"Changed since the freeze: {', '.join(files)}")
    else:
        print("Nothing changed since the freeze.")
