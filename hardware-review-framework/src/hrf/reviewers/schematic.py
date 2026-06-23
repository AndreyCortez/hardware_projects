"""Schematic review agent - analyzes schematic topology and connections."""

from hrf.extract.models import ReviewContext
from hrf.llm.base import BaseLLM
from hrf.reviewers.base import BaseReviewer


class SchematicReviewer(BaseReviewer):
    name = "schematic"

    def __init__(self, context: ReviewContext, llm: BaseLLM):
        super().__init__(context, llm)

    def system_prompt(self) -> str:
        return """You are an expert hardware design engineer reviewing a schematic.
Analyze the design for:
1. **Topology issues**: Incorrect connections, missing pull-up/down resistors
2. **Pin conflicts**: I/O pin conflicts, voltage mismatches, missing level shifters
3. **Missing components**: Bypass caps, protection diodes, series termination
4. **Interface issues**: I2C pull-ups, USB series resistors, audio signal chain
5. **General best practices**: Layout concerns, datasheet compliance

Format your findings with clear headings:
## Critical
## Warning
## Info
## Recommendation

For each finding, specify the component(s) involved and what should be checked."""

    def build_user_prompt(self) -> str:
        lines = [f"# Schematic Review: {self.context.project_name}", ""]

        # BOM summary
        lines.append("## Bill of Materials")
        for entry in self.context.bom:
            parts = [f"- {entry.designator or '?'}"]
            if entry.value:
                parts.append(f" [{entry.value}]")
            parts.append(f" - {entry.description[:60]}")
            if entry.lcsc_part:
                parts.append(f" ({entry.lcsc_part})")
            lines.append("".join(parts))

        lines.append("")
        lines.append("## Sheets")
        for sheet in self.context.sheets:
            lines.append(f"### {sheet.name}")
            for comp in sheet.components:
                des = comp.designator or "?"
                lines.append(f"  {des}: {comp.name} ({comp.value})")
            lines.append("")

        # Datasheet context for key ICs
        if self.context.datasheet_texts:
            lines.append("## Datasheet Extracts (key ICs)")
            for lcsc_id, text in self.context.datasheet_texts.items():
                if text:
                    lines.append(f"--- {lcsc_id} ---")
                    lines.append(text[:2000])
                    lines.append("")

        lines.append("""
Please review this schematic thoroughly. Focus on:
- Are all power pins correctly connected?
- Are decoupling capacitors present near each IC?
- Are there any floating/unconnected pins that should be terminated?
- Is the audio chain correctly designed?
- Are I2C/SPI pull-up resistors present and correct values?
- Any potential noise or coupling issues?
""")
        return "\n".join(lines)


class PowerReviewer(BaseReviewer):
    name = "power"

    def __init__(self, context: ReviewContext, llm: BaseLLM):
        super().__init__(context, llm)

    def system_prompt(self) -> str:
        return """You are a power electronics expert reviewing a PCB design.
Analyze the power delivery network for:
1. **Power tree**: Input source → regulators → each load, voltage/current margins
2. **Decoupling**: Adequate capacitors at each power rail, proper values
3. **Thermal**: Power dissipation in regulators, need for heatsinks
4. **Sequencing**: Power-up sequence requirements for ICs
5. **Efficiency**: Regulator efficiency at expected load currents

Format findings as:
## Critical
## Warning
## Info
## Recommendation"""

    def build_user_prompt(self) -> str:
        lines = [f"# Power Review: {self.context.project_name}", ""]

        # Power-related components
        lines.append("## Power Components")
        power_keywords = ["regulator", "ldo", "buck", "boost", "power", "inductor",
                          "diode", "capacitor", "cap"]

        for entry in self.context.bom:
            desc_lower = entry.description.lower()
            if any(kw in desc_lower for kw in power_keywords):
                lines.append(f"- {entry.designator}: {entry.description}")
                lines.append(f"  LCSC: {entry.lcsc_part} | MPN: {entry.mpn}")
                lines.append(f"  Attrs: {dict(list(entry.attrs.items())[:10])}")
                lines.append("")

        if self.context.datasheet_texts:
            lines.append("## Datasheet Extracts (power ICs)")
            for lcsc_id, text in self.context.datasheet_texts.items():
                if any(pwr_id in lcsc_id.upper() for pwr_id in
                       ["AMS1117", "AP63203", "SS34", "FXL0530", "SMDRI"]):
                    lines.append(f"--- {lcsc_id} ---")
                    lines.append(text[:3000])
                    lines.append("")

        lines.append("""
Please analyze the power delivery for this design:
- Input voltage range and protection
- Each regulator's efficiency at expected load
- Decoupling capacitor adequacy
- Thermal considerations
- Any power sequencing requirements
""")
        return "\n".join(lines)


class BOMReviewer(BaseReviewer):
    name = "bom"

    def __init__(self, context: ReviewContext, llm: BaseLLM):
        super().__init__(context, llm)

    def system_prompt(self) -> str:
        return """You are a supply chain and BOM review expert.
Analyze the Bill of Materials for:
1. **Availability**: Are parts in stock at JLCPCB/LSCS?
2. **Alternatives**: Better/cheaper alternatives available
3. **Obsolete parts**: Any end-of-life or hard-to-find components
4. **Cost optimization**: Suggestions for cost reduction
5. **Completeness**: Missing values, footprints, or specs

Format findings as:
## Critical
## Warning
## Info
## Recommendation"""

    def build_user_prompt(self) -> str:
        lines = [f"# BOM Review: {self.context.project_name}", ""]
        lines.append(f"Total unique parts: {len(self.context.bom)}")
        lines.append("")

        lines.append("## Full BOM")
        lines.append("Designator | Value | LCSC# | Manufacturer | MPN | Footprint | Class | Qty")
        lines.append("-" * 100)
        for entry in self.context.bom:
            lines.append(
                f"{entry.designator or '-'} | {entry.value[:20]} | "
                f"{entry.lcsc_part or '-'} | {entry.manufacturer[:15]} | "
                f"{entry.mpn[:20]} | {entry.footprint[:15]} | "
                f"{entry.jlcpcb_class or '-'} | {entry.quantity}"
            )

        lines.append("""
Please review this BOM:
- Are there any parts marked Extended that have Basic alternatives?
- Are any parts obsolete or hard to source?
- Are there mismatches between specified values and actual parts?
- Suggest cost optimizations (consolidation, alternative manufacturers)
- Is the BOM complete (all values filled)?
""")
        return "\n".join(lines)
