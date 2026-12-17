"""Claim a card before transcribing it, so parallel hunters never duplicate.

    python3 tools/claim_card.py virdon-bill_1957_6col      # prints OK or TAKEN
    python3 tools/claim_card.py --list

KEY = lastname-firstname_YEAR_side, lowercase ASCII (side: 3col = basic,
6col = advanced; YEAR may be HOF or 1960-orig). A key is TAKEN if a file
for it is already in data/real_cards/transcriptions/ or another hunter
claimed it in .card_claims.txt (repository root, git-ignored; shared by
every worktree of this clone through the main checkout). The lock is a
plain lock file, so this works on Windows, macOS and Linux.
"""

import os
import re
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent


def _main_checkout() -> Path:
    """The main worktree, so agents in separate git worktrees share claims."""
    try:
        common = subprocess.run(
            ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
            cwd=HERE, capture_output=True, text=True, check=True).stdout.strip()
        return Path(common).parent
    except (OSError, subprocess.CalledProcessError):
        return HERE


ROOT = _main_checkout()
CLAIMS = ROOT / ".card_claims.txt"
LOCK = ROOT / ".card_claims.lock"
KEY = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)+_(?:\d{4}(?:-orig)?|hof|undated)_(?:3col|6col)$")


def corpus_keys() -> set[str]:
    keys = set()
    for path in (HERE / "data" / "real_cards" / "transcriptions").glob("som_*.json"):
        m = re.match(r"som_(?:batter|pitcher)_(.+?)_(3col|6col)(?:_unofficial)?$", path.stem)
        if m:
            keys.add(f"{m.group(1).lower()}_{m.group(2)}")
    return keys


def _locked(fn):
    for _ in range(200):
        try:
            fd = os.open(LOCK, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            break
        except FileExistsError:
            time.sleep(0.05)
    else:
        sys.exit(f"could not get {LOCK} (delete it if no hunter is running)")
    try:
        return fn()
    finally:
        os.close(fd)
        os.remove(LOCK)


def claimed() -> set[str]:
    return set(CLAIMS.read_text().split()) if CLAIMS.exists() else set()


def main(argv) -> int:
    if argv[:1] == ["--list"]:
        print("\n".join(sorted(claimed() | corpus_keys())))
        return 0
    if len(argv) != 1 or not KEY.match(argv[0]):
        sys.exit(__doc__)
    key = argv[0]

    def claim():
        if key in claimed() or key in corpus_keys():
            return "TAKEN"
        with CLAIMS.open("a") as fh:
            fh.write(key + "\n")
        return "OK"

    print(_locked(claim))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
