"""Set the collector's PyKX threading mode before any test imports PyKX."""

import os

os.environ["PYKX_THREADING"] = "1"
