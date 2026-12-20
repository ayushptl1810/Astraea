"""Keep the suite offline: the Stage 1 harbour lookalike filter would otherwise query OpenStreetMap."""

import os

os.environ.setdefault("SPILL_HARBOUR_FILTER", "0")
