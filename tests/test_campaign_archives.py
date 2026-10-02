from __future__ import annotations

import importlib.util
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def load_script(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


publisher = load_script("push_campaign_status", ROOT / "scripts" / "push_campaign_status.py")
restore = load_script("decompress_campaign_archives", ROOT / "scripts" / "decompress_campaign_archives.py")


def restore_all(index, archive_dir: Path, output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output_dir.parent) as temp_name:
        temp_dir = Path(temp_name)
        for bundle in sorted(index["bundles"], key=lambda item: item["sequence"]):
            joined = restore.concatenate_and_verify(bundle, archive_dir, temp_dir)
            restore.extract_bundle(joined, output_dir)
            joined.unlink()
    restore.verify_restored_files(index, output_dir)


def test_incremental_archive_roundtrip_and_overwrite(tmp_path):
    campaign = tmp_path / "campaign"
    archive = tmp_path / "archive"
    restored = tmp_path / "restored"
    campaign.mkdir()

    (campaign / "manifest.json").write_text('{"campaign": {"total_runs": 1}}\n', encoding="utf-8")
    result = campaign / "artifacts" / "runs" / "result.json"
    result.parent.mkdir(parents=True)
    result.write_text("first version\n" * 200, encoding="utf-8")

    index, first = publisher.archive_changed_data(
        output_dir=campaign,
        archive_dir=archive,
        campaign_id="test-campaign",
        source_sha="abc123",
        chunk_bytes=128,
        xz_preset=0,
        xz_extreme=False,
        min_stable_age=0,
    )

    assert first is not None
    assert first["file_count"] == 2
    assert len(first["parts"]) >= 1
    restore_all(index, archive, restored)
    assert (restored / "artifacts" / "runs" / "result.json").read_text(encoding="utf-8") == result.read_text(encoding="utf-8")

    result.write_text("second version\n" * 300, encoding="utf-8")
    index, second = publisher.archive_changed_data(
        output_dir=campaign,
        archive_dir=archive,
        campaign_id="test-campaign",
        source_sha="abc123",
        chunk_bytes=128,
        xz_preset=0,
        xz_extreme=False,
        min_stable_age=0,
    )

    assert second is not None
    assert second["file_count"] == 1
    assert second["sequence"] == 2

    restored2 = tmp_path / "restored2"
    restore_all(index, archive, restored2)
    assert (restored2 / "artifacts" / "runs" / "result.json").read_text(encoding="utf-8") == result.read_text(encoding="utf-8")


def test_restore_rejects_parent_traversal():
    try:
        restore.safe_relative_path("../escape")
    except RuntimeError:
        pass
    else:
        raise AssertionError("parent traversal was not rejected")
