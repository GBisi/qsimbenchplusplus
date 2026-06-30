from __future__ import annotations

import json
import multiprocessing as mp
from pathlib import Path

from mqt_campaign.json_utils import atomic_write_json


def _write_json(path: str, index: int) -> None:
    atomic_write_json(Path(path), {"index": index, "payload": "x" * 10_000})


def test_atomic_write_json_allows_parallel_writers(tmp_path):
    path = tmp_path / "shared.json"
    processes = [mp.Process(target=_write_json, args=(str(path), index)) for index in range(8)]

    for process in processes:
        process.start()
    for process in processes:
        process.join()

    assert [process.exitcode for process in processes] == [0] * len(processes)
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["index"] in range(8)
    assert payload["payload"] == "x" * 10_000
    assert not list(tmp_path.glob("*.tmp"))
