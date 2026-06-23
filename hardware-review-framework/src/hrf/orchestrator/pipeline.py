"""Pipeline: runs review agents and collects results."""

import asyncio
from datetime import datetime
from typing import Optional

from hrf.extract.models import ReviewContext, ReviewerResult
from hrf.llm.base import BaseLLM
from hrf.reviewers.base import BaseReviewer
from hrf.reviewers.schematic import (
    BOMReviewer,
    PowerReviewer,
    SchematicReviewer,
)

REVIEWER_MAP: dict[str, type[BaseReviewer]] = {
    "schematic": SchematicReviewer,
    "power": PowerReviewer,
    "bom": BOMReviewer,
}


def list_available_agents() -> list[str]:
    return sorted(REVIEWER_MAP.keys())


async def run_review(
    context: ReviewContext,
    llm: BaseLLM,
    agents: list[str],
) -> list[ReviewerResult]:
    """Run selected review agents in parallel."""
    selected = []
    for name in agents:
        if name in REVIEWER_MAP:
            selected.append(REVIEWER_MAP[name](context, llm))
        else:
            print(f"Warning: unknown agent '{name}', skipping")

    if not selected:
        return []

    async def run_one(reviewer: BaseReviewer) -> ReviewerResult:
        try:
            return await reviewer.review()
        except Exception as e:
            return ReviewerResult(
                agent_name=reviewer.name,
                summary=f"Error: {e}",
                raw_output=f"Review failed: {e}",
            )

    results = await asyncio.gather(*[run_one(r) for r in selected])
    return list(results)
