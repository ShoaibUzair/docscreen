"""Settings for the project, read from a .env file next to the code.

Nothing secret lives in the code or in .env. Login is handled by gcloud
(`gcloud auth application-default login`), so there are no key files.

To add a new setting: add a line to .env.example, read it in
get_settings() below, and use settings["your_name"] where you need it.
"""

import os
from pathlib import Path

ENV_FILE = Path(__file__).resolve().parent.parent / ".env"


def load_env_file(path: Path = ENV_FILE) -> None:
    """Read KEY=VALUE lines from .env into environment variables."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


def get_settings() -> dict:
    """Return all settings, and fail with a clear message if one is missing."""
    load_env_file()
    settings = {
        "project": os.environ.get("GCP_PROJECT", ""),
        "docai_location": os.environ.get("DOCAI_LOCATION", "us"),
        "processor_id": os.environ.get("DOCAI_PROCESSOR_ID", ""),
        "bucket": os.environ.get("GCS_BUCKET", ""),
        "bq_dataset": os.environ.get("BQ_DATASET", "invoice_ai"),
        "bq_location": os.environ.get("BQ_LOCATION", "US"),
    }
    # A value still starting with "your-" or "paste-" is an unfilled placeholder.
    required = ("project", "processor_id", "bucket")
    missing = [
        name for name in required
        if not settings[name] or settings[name].startswith(("your-", "paste-"))
    ]
    if missing:
        raise RuntimeError(
            "Settings are missing. Copy .env.example to .env and fill in "
            "GCP_PROJECT, DOCAI_PROCESSOR_ID and GCS_BUCKET."
        )
    return settings
