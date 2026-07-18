"""Test environment: isolated SQLite dir, forced local vector driver.

Must run before any app import — pytest loads conftest first.
"""

import os
import tempfile

os.environ["WOODSHED_DATA_DIR"] = tempfile.mkdtemp(prefix="woodshed-test-")
# Force the local vector driver: empty strings are falsy in the driver check,
# and load_dotenv() never overrides variables that are already set.
os.environ["MOSS_PROJECT_ID"] = ""
os.environ["MOSS_PROJECT_KEY"] = ""
os.environ["AI_PROVIDER"] = "stub"
