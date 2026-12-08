import asyncio
import json
import logging
import os
import time
from typing import Optional
from litellm import acompletion
from orchestrator.mock_llm import generate_mock_dag, generate_preset_dag
from orchestrator.models import GoalDecompositionResponse, LLMUsage

logger = logging.getLogger(__name__)
SYSTEM_PROMPT = """You are the Lead Product Manager AI agent in a 2D software office simulation.
Decompose the user's software goal into 6-10 granular subtasks formatted strictly as JSON matching this schema:
{
  "goal_summary": "short summary",
  "tasks": [
    {
      "id": "TASK-01",
      "title": "Short title",
      "description": "Concrete deliverable",
      "required_role": "Product Manager | System Architect | Frontend Developer | Backend Developer | Data Engineer | QA Engineer | DevOps Engineer",
      "estimated_ticks": 70,
      "depends_on": [],
      "target_zone": "planning_room | qa_bench | release_terminal | coffee_lounge"
    }
  ]
}
Ensure valid task IDs and no circular dependencies."""


def _estimate_tokens(text: str) -> int:
    return max(1, (len(text) + 3) // 4)


def _mock_decomposition(
    goal_prompt: str,
    preset_id: Optional[str] = None,
) -> GoalDecompositionResponse:
    result = generate_preset_dag(preset_id) if preset_id else generate_mock_dag(goal_prompt)
    prompt_tokens = _estimate_tokens(f"{SYSTEM_PROMPT}\n{goal_prompt}")
    completion_text = json.dumps(result.model_dump(mode="json"), sort_keys=True)
    completion_tokens = _estimate_tokens(completion_text)
    result.set_llm_usage(
        LLMUsage(
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=prompt_tokens + completion_tokens,
            latency_seconds=0.02 + (prompt_tokens + completion_tokens) / 100000,
            cost_usd=0.0,
            tokens_estimated=True,
            latency_estimated=True,
            cost_estimated=True,
        )
    )
    return result


async def decompose_goal(
    goal_prompt: str,
    preset_id: Optional[str] = None,
) -> GoalDecompositionResponse:
    if preset_id:
        return _mock_decomposition(goal_prompt, preset_id)

    mode = os.getenv("LLM_MODE", "mock").lower()
    api_key = os.getenv("OPENAI_API_KEY", "")

    if mode != "live" or not api_key or api_key == "sk-placeholder":
        return _mock_decomposition(goal_prompt)

    try:
        started_at = time.perf_counter()
        response = await asyncio.wait_for(
            acompletion(
                model=os.getenv("LLM_MODEL", "gpt-4o-mini"),
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": goal_prompt},
                ],
                response_format={"type": "json_object"},
                temperature=0.2,
            ),
            timeout=4.0,
        )
        latency_seconds = time.perf_counter() - started_at
        raw = response.choices[0].message.content
        parsed = GoalDecompositionResponse.model_validate_json(raw)
        if parsed.tasks:
            response_usage = getattr(response, "usage", None)
            reported_prompt_tokens = getattr(response_usage, "prompt_tokens", None)
            reported_completion_tokens = getattr(response_usage, "completion_tokens", None)
            estimated_prompt_tokens = _estimate_tokens(f"{SYSTEM_PROMPT}\n{goal_prompt}")
            estimated_completion_tokens = _estimate_tokens(raw)
            prompt_tokens = (
                reported_prompt_tokens
                if isinstance(reported_prompt_tokens, int) and reported_prompt_tokens >= 0
                else estimated_prompt_tokens
            )
            completion_tokens = (
                reported_completion_tokens
                if isinstance(reported_completion_tokens, int) and reported_completion_tokens >= 0
                else estimated_completion_tokens
            )
            reported_total_tokens = getattr(response_usage, "total_tokens", None)
            total_tokens = (
                reported_total_tokens
                if isinstance(reported_total_tokens, int) and reported_total_tokens >= 0
                else prompt_tokens + completion_tokens
            )
            hidden_params = getattr(response, "_hidden_params", {})
            reported_cost = (
                hidden_params.get("response_cost")
                if isinstance(hidden_params, dict)
                else None
            )
            cost_is_actual = isinstance(reported_cost, (int, float)) and reported_cost >= 0
            parsed.set_llm_usage(
                LLMUsage(
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                    total_tokens=total_tokens,
                    latency_seconds=latency_seconds,
                    cost_usd=float(reported_cost) if cost_is_actual else 0.0,
                    tokens_estimated=(
                        not isinstance(reported_prompt_tokens, int)
                        or not isinstance(reported_completion_tokens, int)
                    ),
                    latency_estimated=False,
                    cost_estimated=not cost_is_actual,
                )
            )
            return parsed
    except Exception:
        logger.exception("Live task decomposition failed; using the deterministic mock DAG")

    return _mock_decomposition(goal_prompt)