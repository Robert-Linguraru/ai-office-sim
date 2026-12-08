import json
import logging
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Iterable, Optional
from uuid import uuid4

from orchestrator.models import LLMUsage

logger = logging.getLogger(__name__)

ORCHESTRATION_MODES = ("CENTRALIZED", "PEER_AUCTION")
SHARED_ZONE_IDS = ("planning_room", "qa_bench", "release_terminal", "coffee_lounge")


class TelemetryTracker:
    def __init__(
        self,
        storage_dir: Optional[Path] = None,
        tick_rate_hz: int = 20,
        clock=time.monotonic,
    ) -> None:
        self.tick_rate_hz = tick_rate_hz
        self._clock = clock
        self.storage_dir = Path(storage_dir) if storage_dir else self._default_storage_dir()
        self.completed_runs = self._load_completed_runs()
        self._current: Optional[dict] = None
        self._started_at_monotonic = 0.0
        self._initial_mode = "CENTRALIZED"
        self._agent_ids: list[str] = []
        self._active_ticks_by_agent: Dict[str, int] = {}
        self._active_ticks_by_mode: Dict[str, Dict[str, int]] = {}
        self._assigned_task_ids: set[str] = set()
        self._last_queue_metrics: Dict[str, dict] = {}

    @staticmethod
    def _default_storage_dir() -> Path:
        configured_dir = os.getenv("TELEMETRY_DIR")
        if configured_dir:
            return Path(configured_dir)

        backend_root = Path(__file__).resolve().parents[1]
        workspace_replays = backend_root.parent / "data" / "replays"
        mounted_replays = backend_root / "data" / "replays"
        replays_dir = workspace_replays if workspace_replays.is_dir() else mounted_replays
        return replays_dir / "telemetry"

    @staticmethod
    def _timestamp() -> str:
        return datetime.now(timezone.utc).isoformat()

    @staticmethod
    def _mode_value(mode: object) -> str:
        value = getattr(mode, "value", mode)
        if value not in ORCHESTRATION_MODES:
            raise ValueError(f"Unknown orchestration mode: {value}")
        return str(value)

    @staticmethod
    def _empty_queue_metrics() -> dict:
        return {"total_wait_ticks": 0, "queue_visits": 0, "average_wait_ticks": 0.0}

    @staticmethod
    def _empty_usage() -> dict:
        return {
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
            "latency_seconds": 0.0,
            "cost_usd": 0.0,
            "tokens_estimated": False,
            "latency_estimated": False,
            "cost_estimated": False,
        }

    def _load_completed_runs(self) -> list[dict]:
        if not self.storage_dir.exists():
            return []

        loaded: list[dict] = []
        for path in sorted(self.storage_dir.glob("*.json")):
            try:
                summary = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                logger.warning("Skipping unreadable telemetry file %s: %s", path, exc)
                continue
            if isinstance(summary, dict) and summary.get("status") == "COMPLETED":
                loaded.append(summary)
            else:
                logger.warning("Skipping invalid completed-run telemetry file %s", path)
        return loaded

    def start_run(
        self,
        goal_prompt: str,
        mode: object,
        agent_ids: Iterable[str],
        queue_metrics: Optional[Dict[str, dict]] = None,
    ) -> str:
        self.discard_current_run()
        self._initial_mode = self._mode_value(mode)
        self._agent_ids = list(agent_ids)
        self._active_ticks_by_agent = {agent_id: 0 for agent_id in self._agent_ids}
        self._active_ticks_by_mode = {
            mode_name: {agent_id: 0 for agent_id in self._agent_ids}
            for mode_name in ORCHESTRATION_MODES
        }
        self._assigned_task_ids = set()
        self._last_queue_metrics = {
            zone_id: {
                "total_wait_ticks": int(
                    (queue_metrics or {}).get(zone_id, {}).get("total_wait_ticks", 0)
                ),
                "queue_visits": int(
                    (queue_metrics or {}).get(zone_id, {}).get("queue_visits", 0)
                ),
            }
            for zone_id in SHARED_ZONE_IDS
        }
        mode_metrics = {}
        for mode_name in ORCHESTRATION_MODES:
            mode_metrics[mode_name] = {
                "total_ticks": 0,
                "duration_seconds": 0.0,
                "delegation_hops": 0,
                "context_reassignments": 0,
                "queue_wait_by_zone": {
                    zone_id: self._empty_queue_metrics() for zone_id in SHARED_ZONE_IDS
                },
                "llm_usage": self._empty_usage(),
            }

        run_id = uuid4().hex
        self._current = {
            "run_id": run_id,
            "goal_prompt": goal_prompt,
            "orchestration_mode": self._initial_mode,
            "started_at": self._timestamp(),
            "finished_at": None,
            "status": "RUNNING",
            "tick_rate_hz": self.tick_rate_hz,
            "total_ticks": 0,
            "duration_seconds": 0.0,
            "wall_duration_seconds": 0.0,
            "simulated_seconds": 0.0,
            "average_speed_multiplier": 0.0,
            "overall_utilization_percent": 0.0,
            "agent_utilization": {},
            "queue_wait_by_zone": {
                zone_id: self._empty_queue_metrics() for zone_id in SHARED_ZONE_IDS
            },
            "average_queue_wait_ticks": 0.0,
            "delegation_hops": 0,
            "context_reassignments": 0,
            "llm_usage": self._empty_usage(),
            "mode_metrics": mode_metrics,
        }
        self._started_at_monotonic = self._clock()
        return run_id

    def discard_current_run(self) -> None:
        self._current = None

    def record_tick(
        self,
        mode: object,
        speed_multiplier: int,
        active_agent_ids: Iterable[str],
        queue_metrics: Dict[str, dict],
    ) -> None:
        if self._current is None:
            return

        mode_name = self._mode_value(mode)
        speed = max(1, speed_multiplier)
        simulated_tick_duration = 1.0 / self.tick_rate_hz
        effective_wall_tick_duration = simulated_tick_duration / speed
        self._current["total_ticks"] += 1
        self._current["duration_seconds"] += effective_wall_tick_duration
        self._current["simulated_seconds"] += simulated_tick_duration
        mode_metrics = self._current["mode_metrics"][mode_name]
        mode_metrics["total_ticks"] += 1
        mode_metrics["duration_seconds"] += effective_wall_tick_duration

        for agent_id in active_agent_ids:
            if agent_id not in self._active_ticks_by_agent:
                continue
            self._active_ticks_by_agent[agent_id] += 1
            self._active_ticks_by_mode[mode_name][agent_id] += 1

        for zone_id in SHARED_ZONE_IDS:
            current_metrics = queue_metrics.get(zone_id, {})
            previous_metrics = self._last_queue_metrics.get(zone_id, {})
            wait_delta = max(
                0,
                int(current_metrics.get("total_wait_ticks", 0))
                - int(previous_metrics.get("total_wait_ticks", 0)),
            )
            visits_delta = max(
                0,
                int(current_metrics.get("queue_visits", 0))
                - int(previous_metrics.get("queue_visits", 0)),
            )
            self._add_queue_metrics(
                self._current["queue_wait_by_zone"][zone_id], wait_delta, visits_delta
            )
            self._add_queue_metrics(
                mode_metrics["queue_wait_by_zone"][zone_id], wait_delta, visits_delta
            )
            self._last_queue_metrics[zone_id] = {
                "total_wait_ticks": int(current_metrics.get("total_wait_ticks", 0)),
                "queue_visits": int(current_metrics.get("queue_visits", 0)),
            }

    @staticmethod
    def _add_queue_metrics(target: dict, wait_delta: int, visits_delta: int) -> None:
        target["total_wait_ticks"] += wait_delta
        target["queue_visits"] += visits_delta
        target["average_wait_ticks"] = (
            target["total_wait_ticks"] / target["queue_visits"]
            if target["queue_visits"]
            else 0.0
        )

    def record_assignment(self, task_id: str, mode: object) -> None:
        if self._current is None:
            return
        mode_name = self._mode_value(mode)
        self._current["delegation_hops"] += 1
        self._current["mode_metrics"][mode_name]["delegation_hops"] += 1
        if task_id in self._assigned_task_ids:
            self._current["context_reassignments"] += 1
            self._current["mode_metrics"][mode_name]["context_reassignments"] += 1
        self._assigned_task_ids.add(task_id)

    def record_context_reassignment(self, mode: object) -> None:
        if self._current is None:
            return
        mode_name = self._mode_value(mode)
        self._current["delegation_hops"] += 1
        self._current["context_reassignments"] += 1
        self._current["mode_metrics"][mode_name]["delegation_hops"] += 1
        self._current["mode_metrics"][mode_name]["context_reassignments"] += 1

    def record_llm_usage(self, usage: LLMUsage) -> None:
        if self._current is None:
            return
        values = usage.model_dump()
        self._add_usage(self._current["llm_usage"], values)
        self._add_usage(
            self._current["mode_metrics"][self._initial_mode]["llm_usage"], values
        )

    @staticmethod
    def _add_usage(target: dict, values: dict) -> None:
        for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
            target[key] += values[key]
        for key in ("latency_seconds", "cost_usd"):
            target[key] += values[key]
        for key in ("tokens_estimated", "latency_estimated", "cost_estimated"):
            target[key] = target[key] or values[key]

    def _summary(self, status: str) -> dict:
        if self._current is None:
            raise RuntimeError("No telemetry run is active")

        summary = json.loads(json.dumps(self._current))
        total_ticks = summary["total_ticks"]
        summary["average_speed_multiplier"] = (
            total_ticks / (summary["duration_seconds"] * self.tick_rate_hz)
            if summary["duration_seconds"]
            else 0.0
        )
        wall_duration = max(0.0, self._clock() - self._started_at_monotonic)
        summary["wall_duration_seconds"] = wall_duration
        summary["status"] = status

        summary["agent_utilization"] = self._utilization_summary(
            self._active_ticks_by_agent, total_ticks
        )
        summary["overall_utilization_percent"] = self._overall_utilization(
            summary["agent_utilization"]
        )
        for mode_name, metrics in summary["mode_metrics"].items():
            mode_ticks = metrics["total_ticks"]
            metrics["simulated_seconds"] = mode_ticks / self.tick_rate_hz
            metrics["agent_utilization"] = self._utilization_summary(
                self._active_ticks_by_mode[mode_name], mode_ticks
            )
            metrics["overall_utilization_percent"] = self._overall_utilization(
                metrics["agent_utilization"]
            )
            metrics["average_queue_wait_ticks"] = self._average_queue_wait(
                metrics["queue_wait_by_zone"]
            )

        summary["average_queue_wait_ticks"] = self._average_queue_wait(
            summary["queue_wait_by_zone"]
        )
        summary["simulated_seconds"] = total_ticks / self.tick_rate_hz
        return summary

    @staticmethod
    def _utilization_summary(active_ticks: Dict[str, int], total_ticks: int) -> dict:
        return {
            agent_id: {
                "active_ticks": ticks,
                "utilization_percent": ticks / total_ticks * 100 if total_ticks else 0.0,
            }
            for agent_id, ticks in active_ticks.items()
        }

    @staticmethod
    def _overall_utilization(agent_utilization: dict) -> float:
        if not agent_utilization:
            return 0.0
        return sum(
            item["utilization_percent"] for item in agent_utilization.values()
        ) / len(agent_utilization)

    @staticmethod
    def _average_queue_wait(queue_metrics: dict) -> float:
        total_ticks = sum(item["total_wait_ticks"] for item in queue_metrics.values())
        total_visits = sum(item["queue_visits"] for item in queue_metrics.values())
        return total_ticks / total_visits if total_visits else 0.0

    def current_snapshot(self) -> Optional[dict]:
        if self._current is None:
            return None
        return self._summary("RUNNING")

    def complete_run(self) -> Optional[dict]:
        if self._current is None:
            return None

        summary = self._summary("COMPLETED")
        summary["finished_at"] = self._timestamp()
        summary["persistence_status"] = "persisted"
        path = self.storage_dir / f"{summary['run_id']}.json"
        try:
            self.storage_dir.mkdir(parents=True, exist_ok=True)
            temporary_path = path.with_suffix(".tmp")
            temporary_path.write_text(
                json.dumps(summary, indent=2, sort_keys=True), encoding="utf-8"
            )
            temporary_path.replace(path)
        except OSError as exc:
            summary["persistence_status"] = "failed"
            summary["persistence_error"] = str(exc)
            logger.exception("Could not persist telemetry run %s", summary["run_id"])

        self.completed_runs.append(summary)
        self._current = None
        return summary

    def snapshot(self) -> dict:
        return {
            "current_run": self.current_snapshot(),
            "completed_runs": list(self.completed_runs),
        }
