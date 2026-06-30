from mqt_campaign.config import make_config
from mqt_campaign.tasks import backend_type, build_tasks, task_summary


def test_backend_type():
    assert backend_type("aer_simulator") == "ideal_simulator"
    assert backend_type("FakeFez") == "fake_noisy"


def test_build_tasks_count_and_fields(tmp_path):
    cfg = make_config(
        campaign_id="c",
        output_dir=tmp_path,
        algorithms="dj,qft",
        sizes="4-5",
        backends="aer_simulator,FakeFez",
        seeds="0,1",
        shots=123,
    )
    tasks = build_tasks(cfg)
    assert len(tasks) == 2 * 2 * 2 * 2
    t = tasks[0]
    assert "run_id" in t
    assert "benchmark_seed" in t
    assert "transpiler_seed" in t
    assert "simulator_seed" in t
    assert t["shots"] == 123


def test_task_summary(tmp_path):
    cfg = make_config(
        campaign_id="c",
        output_dir=tmp_path,
        algorithms="dj",
        sizes="4",
        backends="aer_simulator",
        seeds="0",
    )
    summary = task_summary(build_tasks(cfg))
    assert summary["total_tasks"] == 1
    assert summary["algorithms"] == ["dj"]
