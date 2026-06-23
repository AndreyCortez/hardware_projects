"""Report generation — aggregates reviewer results into a markdown report."""

from datetime import datetime
from typing import Optional

from hrf.extract.models import ReviewerResult


def generate_report(
    project_name: str,
    results: list[ReviewerResult],
    agents_used: list[str],
) -> str:
    """Generate a comprehensive markdown report from review results."""
    lines = [
        f"# Hardware Review Report: {project_name}",
        f"**Generated**: {datetime.now().isoformat()}",
        f"**Agents**: {', '.join(agents_used)}",
        f"**Findings**: {sum(len(r.findings) for r in results)} total",
        "",
        "---",
        "",
    ]

    for result in results:
        lines.append(f"## {result.agent_name.title()} Review")
        lines.append("")

        if result.findings:
            # Group by severity
            by_severity: dict[str, list[str]] = {
                "critical": [],
                "warning": [],
                "info": [],
                "recommendation": [],
            }
            for f in result.findings:
                sev = f.severity if f.severity in by_severity else "info"
                by_severity[sev].append(
                    f"- **[{f.title}]**"
                    + (f" ({f.component})" if f.component else "")
                    + f": {f.description}"
                )

            for sev in ["critical", "warning", "info", "recommendation"]:
                items = by_severity[sev]
                if items:
                    lines.append(f"### {sev.title()}")
                    lines.extend(items)
                    lines.append("")

        # Raw LLM output
        if result.raw_output:
            lines.append("### Analysis")
            lines.append("")
            lines.append(result.raw_output)
            lines.append("")

        lines.append("---")
        lines.append("")

    if not any(r.findings for r in results) and not any(
        r.raw_output for r in results
    ):
        lines.append("*No findings or analysis generated.*")

    return "\n".join(lines)
