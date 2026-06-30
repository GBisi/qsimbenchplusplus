"""Default campaign parameters."""

DEFAULT_ALGORITHMS = [
    "dj",
    "qaoa",
    "qft",
    "randomcircuit",
    "qnn",
    "vqe_real_amp",
    "bv",
    "ae",
]

DEFAULT_SIZES = list(range(4, 14))

DEFAULT_BACKENDS = [
    "FakeFez",
    "FakeTorino",
    "FakeSherbrooke",
    "FakeKyoto",
    "FakeKyiv",
    "FakeKawasaki",
    "FakeAachen",
    "FakeMarrakesh",
    "aer_simulator",
]

DEFAULT_SEEDS = [0, 1, 2, 3, 4]
DEFAULT_SHOTS = 100_000
DEFAULT_OPTIMIZATION_LEVEL = 1
