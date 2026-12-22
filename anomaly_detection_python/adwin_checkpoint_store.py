"""PostgreSQL checkpoint helpers for ADWIN shadow state."""
from __future__ import annotations

import json
from typing import Any

UPSERT_ADWIN_CHECKPOINT = """
INSERT INTO public.adwin_signal_checkpoint
 (signal_name, detector_version, state_version, last_event_time,
  last_observation_id, state, revision, mode, updated_at)
VALUES (%s,%s,%s,%s,%s,%s::jsonb,%s,%s,now())
ON CONFLICT (signal_name, detector_version) DO UPDATE SET
 state_version=EXCLUDED.state_version,
 last_event_time=EXCLUDED.last_event_time,
 last_observation_id=EXCLUDED.last_observation_id,
 state=EXCLUDED.state, revision=EXCLUDED.revision,
 mode=EXCLUDED.mode, updated_at=now()
"""


def checkpoint_values(signal_name: str, detector_version: str, detector, revision: int | None = None):
    state = detector.checkpoint_payload()
    if revision is None:
        revisions = [int(item.get("revision", 0)) for item in state.get("observations", {}).values()]
        revision = max(revisions, default=0)
    return (
        signal_name, detector_version, "ad5.adwin.state.v1",
        state.get("last_event_time"), state.get("last_observation_id"),
        json.dumps(state), revision, "SHADOW_ONLY",
    )
