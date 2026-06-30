import json
import subprocess
import sys


def test_cli_dry_run_without_quantum_dependencies(tmp_path):
    cmd = [
        sys.executable,
        "-m",
        "mqt_campaign.cli",
        "--campaign-id",
        "drytest",
        "--output-dir",
        str(tmp_path / "campaign"),
        "--algorithms",
        "dj",
        "--sizes",
        "4",
        "--backends",
        "aer_simulator",
        "--seeds",
        "0,1",
        "--shots",
        "10",
        "--dry-run",
    ]
    completed = subprocess.run(cmd, check=True, capture_output=True, text=True)
    payload = json.loads(completed.stdout)
    assert payload["success"] is True
    assert payload["dry_run"] is True
    assert payload["summary"]["total_tasks"] == 2
    assert (tmp_path / "campaign" / "manifest.json").exists()
    assert (tmp_path / "campaign" / "tasks_full.json").exists()
