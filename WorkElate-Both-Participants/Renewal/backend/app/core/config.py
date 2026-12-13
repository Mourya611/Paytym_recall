"""Backend configuration for dataset roots and benchmark artifacts."""
from pathlib import Path

RENEWAL_ROOT = Path(__file__).resolve().parents[3]
DATA_ROOT = RENEWAL_ROOT / "data"
BENCHMARK_JSON_PATH = RENEWAL_ROOT / "benchmark_results.json"

AVAILABLE_DATASETS = {
    "1000": DATA_ROOT / "1000" / "renewal",
    "10000": DATA_ROOT / "10000" / "renewal",
}
DEFAULT_DATASET_SIZE = "1000"
