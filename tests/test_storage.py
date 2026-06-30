from mqt_campaign.json_utils import atomic_write_json
from mqt_campaign.storage import CampaignWriter, completed_marker_path, is_run_completed


def test_is_run_completed_only_skips_success_markers(tmp_path):
    run_id = "run-1"
    marker = completed_marker_path(tmp_path, run_id)

    assert is_run_completed(tmp_path, run_id) is False

    atomic_write_json(marker, {"run_id": run_id, "status": "failed"})
    assert is_run_completed(tmp_path, run_id) is False

    atomic_write_json(marker, {"run_id": run_id, "status": "success"})
    assert is_run_completed(tmp_path, run_id) is True


def test_campaign_writer_continues_after_existing_table_batches(tmp_path):
    existing = tmp_path / "tables" / "runs" / "part-000003.parquet"
    existing.parent.mkdir(parents=True)
    existing.write_text("placeholder", encoding="utf-8")

    writer = CampaignWriter(tmp_path)

    assert writer.batch_index == 4
