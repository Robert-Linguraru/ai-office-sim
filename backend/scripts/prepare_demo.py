import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Optional, Sequence


BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

from orchestrator.mock_llm import list_preset_scenarios
from replay.engine import ReplayEngine


async def prepare(output_dir: Optional[Path]) -> list[dict]:
    replay_engine = ReplayEngine(storage_dir=output_dir)
    await replay_engine.ensure_golden_replays(list_preset_scenarios())
    return replay_engine.list_replays()


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate and verify the three offline golden office-simulation replays."
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help="Replay output directory (defaults to REPLAY_DIR or data/replays).",
    )
    args = parser.parse_args(argv)

    replays = asyncio.run(prepare(args.output_dir))
    golden_replays = [replay for replay in replays if replay.get("is_golden")]
    if len(golden_replays) < len(list_preset_scenarios()):
        raise RuntimeError(
            f"Expected {len(list_preset_scenarios())} golden replays; found {len(golden_replays)}"
        )
    print(json.dumps(golden_replays, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
