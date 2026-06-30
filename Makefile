PYTHON ?= python3
UV ?= uv
HAS_UV := $(shell command -v $(UV) 2>/dev/null)
ifneq ($(HAS_UV),)
RUN ?= $(UV) run
RUN_DEV ?= $(UV) run --extra dev
else
RUN ?=
RUN_DEV ?=
endif
PIP ?= $(PYTHON) -m pip
CAMPAIGN_ID ?= quickstart
OUTPUT_DIR ?= campaigns/$(CAMPAIGN_ID)
ALGORITHMS ?=
SIZES ?=
BACKENDS ?=
SEEDS ?=
SHOTS ?= 100000
WORKERS ?= 10
AER_THREADS ?= 1
OPT_LEVEL ?= 1

BASE_ARGS = --campaign-id $(CAMPAIGN_ID) --output-dir $(OUTPUT_DIR) --shots $(SHOTS) --workers $(WORKERS) --aer-threads-per-worker $(AER_THREADS) --optimization-level $(OPT_LEVEL)

ifneq ($(strip $(ALGORITHMS)),)
BASE_ARGS += --algorithms $(ALGORITHMS)
endif
ifneq ($(strip $(SIZES)),)
BASE_ARGS += --sizes $(SIZES)
endif
ifneq ($(strip $(BACKENDS)),)
BASE_ARGS += --backends $(BACKENDS)
endif
ifneq ($(strip $(SEEDS)),)
BASE_ARGS += --seeds $(SEEDS)
endif

.PHONY: help install install-dev test lint format defaults dry-run campaign pilot quickstart clean zip

help:
	@echo "Targets:"
	@echo "  make install       Install runtime dependencies"
	@echo "  make install-dev   Install runtime + dev dependencies"
	@echo "  make test          Run tests"
	@echo "  make defaults      Print default campaign axes"
	@echo "  make dry-run       Write manifest/task list without executing runs"
	@echo "  make pilot         Run a small pilot campaign"
	@echo "  make campaign      Run campaign with current variables"
	@echo "  make quickstart    Dry run followed by a tiny executable run"
	@echo "  make clean         Remove local campaign outputs and caches"
	@echo ""
	@echo "Variables:"
	@echo "  ALGORITHMS=dj,qft SIZES=4-6 BACKENDS=aer_simulator,FakeFez SEEDS=0,1 SHOTS=100000 WORKERS=4"

install:
	$(PIP) install -e .

install-dev:
	$(PIP) install -e ".[dev]"

test:
	$(RUN_DEV) $(PYTHON) -m pytest

lint:
	$(RUN_DEV) $(PYTHON) -m ruff check src tests

format:
	$(RUN_DEV) $(PYTHON) -m ruff check --fix src tests

defaults:
	$(RUN) $(PYTHON) -m mqt_campaign.cli --print-defaults

dry-run:
	$(RUN) $(PYTHON) -m mqt_campaign.cli $(BASE_ARGS) --dry-run

campaign:
	$(RUN) $(PYTHON) -m mqt_campaign.cli $(BASE_ARGS)

pilot:
	$(RUN) $(PYTHON) -m mqt_campaign.cli --campaign-id pilot --output-dir campaigns/pilot --algorithms dj,qft --sizes 4,5 --backends aer_simulator --seeds 0 --shots 100 --workers 2

quickstart:
	$(RUN) $(PYTHON) -m mqt_campaign.cli --campaign-id quickstart_dry --output-dir campaigns/quickstart_dry --algorithms dj --sizes 4 --backends aer_simulator --seeds 0 --shots 10 --dry-run
	$(RUN) $(PYTHON) -m mqt_campaign.cli --campaign-id quickstart_run --output-dir campaigns/quickstart_run --algorithms dj --sizes 4 --backends aer_simulator --seeds 0 --shots 10 --workers 1

clean:
	rm -rf campaigns .pytest_cache .ruff_cache build dist *.egg-info src/*.egg-info

zip:
	cd .. && zip -r mqt-campaign-runner.zip mqt-campaign-runner -x 'mqt-campaign-runner/.git/*' 'mqt-campaign-runner/.pytest_cache/*' 'mqt-campaign-runner/.ruff_cache/*' 'mqt-campaign-runner/campaigns/*'
