from mqt_campaign.worker import should_store_shot_outcomes


def test_should_store_shot_outcomes_defaults_to_true():
    assert should_store_shot_outcomes({}) is True


def test_should_store_shot_outcomes_respects_false():
    assert should_store_shot_outcomes({"store_shot_outcomes": False}) is False
