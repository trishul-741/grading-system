"""Reuse the 8A script contracts without changing the frozen audit utilities."""

import sys
from pathlib import Path

AUDIT_ROOT = Path(__file__).resolve().parents[1]
PACKET_ROOT = AUDIT_ROOT / "annotation_private"
WORK_ROOT = PACKET_ROOT / "milestone_8b"
REVISION = "4d9ffacbeb4dc5a86793b78736b94e0907834d53"

# The 8A utilities also run directly as scripts and use sibling imports.
sys.path.insert(0, str(AUDIT_ROOT))
try:
    import annotation_common as packets
    import validate_annotations as validator
finally:
    sys.path.pop(0)
