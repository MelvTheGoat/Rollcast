"""Settings for all tests."""

import os

# Tests already run side by side. More threads inside each one only make them wait for each other.
os.environ.setdefault("OMP_NUM_THREADS", "1")
