"""Guard historical source files without executing any locked evaluation."""

import json
from hashlib import sha256
from pathlib import Path


def test_frozen_research_sources() -> None:
    root = Path(__file__).resolve().parents[2] / "scripts" / "desk_lab"
    lock = (root / "v2" / "lock.json").read_bytes()
    assert (
        sha256(lock).hexdigest()
        == "461500a6657adc4b045a821650a98da9215bbd42339f578af1be6127171eb677"
    )
    hashes = json.loads(lock)["hashes"]
    for path in (root / "spot.py", root / "v2/engine.py", root / "v2/select_rule.py"):
        assert sha256(path.read_bytes()).hexdigest() == hashes[path.name], path
