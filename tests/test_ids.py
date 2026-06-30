from mqt_campaign.ids import derive_seed, make_run_id


def task(seed=0):
    return {
        "campaign_id": "c",
        "algorithm": "qft",
        "circuit_size": 5,
        "backend_name": "aer_simulator",
        "shots": 100000,
        "user_seed": seed,
        "optimization_level": 1,
    }


def test_make_run_id_is_stable():
    assert make_run_id(task(0)) == make_run_id(task(0))


def test_make_run_id_changes_with_seed():
    assert make_run_id(task(0)) != make_run_id(task(1))


def test_derive_seed_is_stable_and_distinct_by_purpose():
    run_id = make_run_id(task(0))
    assert derive_seed(0, run_id, "transpiler") == derive_seed(0, run_id, "transpiler")
    assert derive_seed(0, run_id, "transpiler") != derive_seed(0, run_id, "simulator")
