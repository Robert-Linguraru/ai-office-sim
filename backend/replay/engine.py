import gzip
import json
import logging
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Optional
from uuid import uuid4

logger = logging.getLogger(__name__)
REPLAY_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


class ReplayEngine:
    """Records full tick snapshots and loads validated replay files."""

    def __init__(self, storage_dir: Optional[Path] = None) -> None:
        configured_dir = os.getenv("REPLAY_DIR")
        self.storage_dir = (
            Path(storage_dir)
            if storage_dir is not None
            else Path(configured_dir)
            if configured_dir
            else Path(__file__).resolve().parents[2] / "data" / "replays"
        )
        self._recording: Optional[dict] = None

    def replay_path(self, replay_id: str) -> Path:
        if not REPLAY_ID_PATTERN.fullmatch(replay_id):
            raise ValueError("Invalid replay identifier")
        return self.storage_dir / f"{replay_id}.json.gz"

    def has_replay(self, replay_id: str) -> bool:
        return self.replay_path(replay_id).is_file()

    def begin_recording(
        self,
        replay_id: Optional[str],
        title: str,
        goal_prompt: str,
        *,
        is_golden: bool = False,
        preset_id: Optional[str] = None,
    ) -> str:
        identifier = replay_id or uuid4().hex
        self.replay_path(identifier)
        self._recording = {
            "replay_id": identifier,
            "title": title,
            "goal_prompt": goal_prompt,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "is_golden": is_golden,
            "preset_id": preset_id,
            "frame_count": 0,
            "frames": [],
        }
        return identifier

    def record_snapshot(self, snapshot: dict) -> None:
        if self._recording is None:
            return
        frame = json.loads(json.dumps(snapshot, separators=(",", ":")))
        if self._recording["frames"] and (
            frame.get("tick_index") == self._recording["frames"][-1].get("tick_index")
        ):
            return
        self._recording["frames"].append(frame)
        self._recording["frame_count"] = len(self._recording["frames"])

    def abort_recording(self) -> None:
        self._recording = None

    def complete_recording(self) -> Optional[dict]:
        if self._recording is None:
            return None
        recording = self._recording
        self._recording = None
        recording["completed_at"] = datetime.now(timezone.utc).isoformat()
        recording["duration_ticks"] = (
            recording["frames"][-1].get("tick_index", 0) if recording["frames"] else 0
        )
        path = self.replay_path(recording["replay_id"])
        temporary_path = path.with_suffix(path.suffix + ".tmp")
        try:
            self.storage_dir.mkdir(parents=True, exist_ok=True)
            with gzip.open(temporary_path, "wt", encoding="utf-8") as replay_file:
                json.dump(recording, replay_file, separators=(",", ":"))
            temporary_path.replace(path)
        except OSError:
            logger.exception("Could not persist replay %s", recording["replay_id"])
            try:
                temporary_path.unlink(missing_ok=True)
            except OSError:
                logger.exception("Could not remove incomplete replay file %s", temporary_path)
            raise

        return {key: value for key, value in recording.items() if key != "frames"}

    def load_replay(self, replay_id: str) -> dict:
        path = self.replay_path(replay_id)
        if not path.is_file():
            raise FileNotFoundError(f"Replay not found: {replay_id}")
        try:
            with gzip.open(path, "rt", encoding="utf-8") as replay_file:
                replay = json.load(replay_file)
        except (OSError, EOFError, json.JSONDecodeError) as exc:
            raise ValueError(f"Replay file is unreadable: {replay_id}") from exc
        if (
            not isinstance(replay, dict)
            or replay.get("replay_id") != replay_id
            or not isinstance(replay.get("frames"), list)
            or not all(isinstance(frame, dict) for frame in replay["frames"])
        ):
            raise ValueError(f"Replay file has an invalid snapshot stream: {replay_id}")
        required_metadata = (
            "title",
            "goal_prompt",
            "created_at",
            "completed_at",
            "frame_count",
            "duration_ticks",
            "is_golden",
        )
        snapshot_fields = (
            "event_type",
            "timestamp",
            "tick_index",
            "system_status",
            "speed_multiplier",
            "goal_prompt",
            "orchestration_mode",
            "system_events",
            "agents",
            "tasks",
            "active_bubbles",
            "zones",
        )
        if (
            any(field not in replay for field in required_metadata)
            or replay["frame_count"] != len(replay["frames"])
            or any(any(field not in frame for field in snapshot_fields) for frame in replay["frames"])
        ):
            raise ValueError(f"Replay file has incomplete snapshot metadata: {replay_id}")
        return replay

    def list_replays(self) -> list[dict]:
        if not self.storage_dir.exists():
            return []
        replays = []
        for path in self.storage_dir.glob("*.json.gz"):
            replay_id = path.name[:-len(".json.gz")]
            if not REPLAY_ID_PATTERN.fullmatch(replay_id):
                continue
            try:
                replay = self.load_replay(replay_id)
            except (OSError, ValueError):
                logger.warning("Skipping invalid replay file %s", path, exc_info=True)
                continue
            replays.append({key: value for key, value in replay.items() if key != "frames"})
        return sorted(replays, key=lambda item: (not item.get("is_golden", False), item["created_at"]))

    async def ensure_golden_replays(self, scenarios: Iterable[dict]) -> None:
        from orchestrator.mock_llm import list_preset_scenarios
        from sim.engine import SimulationEngine

        for scenario in scenarios or list_preset_scenarios():
            replay_id = f"golden-{scenario['id']}"
            if self.has_replay(replay_id):
                try:
                    existing = self.load_replay(replay_id)
                    if existing["is_golden"] and existing["frames"]:
                        continue
                except ValueError:
                    logger.warning("Regenerating invalid golden replay %s", replay_id)

            engine = SimulationEngine()
            engine.replay_engine = ReplayEngine(storage_dir=self.storage_dir)
            await engine.inject_goal(
                scenario["prompt"],
                preset_id=scenario["id"],
                replay_id=replay_id,
                is_golden=True,
                replay_title=f"Golden Run: {scenario['label']}",
            )
            deadline = time.monotonic() + 30.0
            while engine.system_status == "RUNNING":
                engine.step()
                if time.monotonic() >= deadline:
                    engine.replay_engine.abort_recording()
                    raise TimeoutError(f"Generating {replay_id} exceeded 30 seconds")
            if engine.system_status != "COMPLETED":
                raise RuntimeError(f"Golden run {replay_id} did not complete successfully")
