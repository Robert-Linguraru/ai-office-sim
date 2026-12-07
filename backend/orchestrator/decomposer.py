import asyncio
import json
import os
from litellm import acompletion
from orchestrator.mock_llm import generate_mock_dag
from orchestrator.models import GoalDecompositionResponse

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


async def decompose_goal(goal_prompt: str) -> GoalDecompositionResponse:
    mode = os.getenv("LLM_MODE", "mock").lower()
    api_key = os.getenv("OPENAI_API_KEY", "")

    if mode != "live" or not api_key or api_key == "sk-placeholder":
        return generate_mock_dag(goal_prompt)

    try:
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
        raw = response.choices[0].message.content
        parsed = GoalDecompositionResponse.model_validate_json(raw)
        if parsed.tasks:
            return parsed
    except Exception:
        pass

    return generate_mock_dag(goal_prompt)