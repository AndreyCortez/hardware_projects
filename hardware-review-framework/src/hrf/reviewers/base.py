"""Base class for all review agents."""

from abc import ABC, abstractmethod

from hrf.extract.models import ReviewContext, ReviewerResult
from hrf.llm.base import BaseLLM


class BaseReviewer(ABC):
    """Abstract base for an AI-powered hardware review agent."""

    name: str = "base"

    def __init__(self, context: ReviewContext, llm: BaseLLM):
        self.context = context
        self.llm = llm

    @abstractmethod
    def system_prompt(self) -> str:
        """System prompt defining the agent's expertise and behavior."""
        ...

    @abstractmethod
    def build_user_prompt(self) -> str:
        """Build the user prompt with project-specific context."""
        ...

    async def review(self) -> ReviewerResult:
        """Run the review and return structured results."""
        sys = self.system_prompt()
        user = self.build_user_prompt()

        raw = await self.llm.generate_with_system(sys, user)

        return self.parse_result(raw)

    def parse_result(self, raw_text: str) -> ReviewerResult:
        """Parse LLM output into structured findings.

        Override in subclasses for custom parsing.
        """
        from hrf.extract.models import ReviewerFinding

        findings = []
        current_category = "general"
        current_severity = "info"

        for line in raw_text.split("\n"):
            line = line.strip()
            lower = line.lower()
            if lower.startswith("critical:") or lower.startswith("## critical"):
                current_severity = "critical"
                current_category = line.split(":")[-1].strip() if ":" in line else "general"
            elif lower.startswith("warning:") or lower.startswith("## warning"):
                current_severity = "warning"
                current_category = line.split(":")[-1].strip() if ":" in line else "general"
            elif lower.startswith("info:") or lower.startswith("## info"):
                current_severity = "info"
                current_category = line.split(":")[-1].strip() if ":" in line else "general"
            elif lower.startswith("recommendation:") or lower.startswith("## recommendation"):
                current_severity = "recommendation"
                current_category = line.split(":")[-1].strip() if ":" in line else "general"

        return ReviewerResult(
            agent_name=self.name,
            summary=raw_text[:500],
            findings=findings,
            raw_output=raw_text,
        )
