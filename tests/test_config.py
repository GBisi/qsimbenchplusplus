from pathlib import Path

import pytest

from mqt_campaign.config import ConfigError, make_config, parse_int_list


def test_parse_int_list_ranges_and_values():
    assert parse_int_list("4-6,8,10-11", []) == [4, 5, 6, 8, 10, 11]


def test_parse_int_list_deduplicates_preserving_order():
    assert parse_int_list("4,4,5,4", []) == [4, 5]


def test_parse_int_list_rejects_descending_range():
    with pytest.raises(ConfigError):
        parse_int_list("8-4", [])


def test_make_config_defaults():
    cfg = make_config(campaign_id="test", output_dir=Path("out"))
    assert cfg.shots == 100_000
    assert cfg.seeds == [0, 1, 2, 3, 4]
    assert "aer_simulator" in cfg.backends
    assert cfg.total_runs == 8 * 10 * 9 * 5


def test_make_config_restrictions():
    cfg = make_config(
        campaign_id="test",
        output_dir="out",
        algorithms="dj,qft",
        sizes="4,6-7",
        backends="aer_simulator,FakeFez",
        seeds="0,2",
    )
    assert cfg.algorithms == ["dj", "qft"]
    assert cfg.sizes == [4, 6, 7]
    assert cfg.backends == ["aer_simulator", "FakeFez"]
    assert cfg.seeds == [0, 2]
    assert cfg.total_runs == 2 * 3 * 2 * 2
