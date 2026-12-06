# One entry point for everything. Reviewers only need `make run` (local) or `make docker-run`.

IMAGE := yubi-illiquid-valuation

.PHONY: install data run bench test ui serve docker-build docker-run docker-test clean

# --inexact: add what is missing, but keep the web UI's extra packages if `make ui` installed them.
install:          ## Install the exact locked dependencies into .venv
	uv sync --frozen --inexact

data: install     ## Regenerate the sample practice market in data/sample (seed 42)
	uv run --frozen illiquid simulate --out data/sample --seed 42

run: install      ## Run the full pipeline end to end on the sample data (writes out/)
	uv run --frozen illiquid run

bench: install    ## Time each stage and the bond maths (writes out/benchmark.json)
	uv run --frozen illiquid bench

test:             ## Run the whole test suite (including the web API tests)
	uv sync --frozen --all-groups
	uv run --frozen --all-groups pytest

ui:               ## Build the web UI and open it on http://localhost:8000 (needs Node 20+)
	uv sync --frozen --all-groups
	cd ui && npm ci --no-audit --no-fund && npm run build
	uv run --frozen --all-groups illiquid serve

serve:            ## Open the already-built UI on http://localhost:8000 (no reinstall, no rebuild)
	uv run --frozen --all-groups illiquid serve

docker-build:     ## Build the container image
	docker build -t $(IMAGE) .

docker-run: docker-build   ## Build and run the pipeline inside the container
	docker run --rm $(IMAGE)

docker-test: docker-build  ## Build and run the test suite inside the container
	docker run --rm $(IMAGE) pytest

clean:            ## Remove caches and generated output
	rm -rf .venv .pytest_cache .hypothesis out reports ui/dist ui/node_modules
