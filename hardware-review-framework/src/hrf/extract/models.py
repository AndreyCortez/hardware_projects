"""Data models for KiCad-based hardware review."""

from dataclasses import dataclass, field
from typing import Optional


@dataclass
class ERCViolation:
    """An Electrical Rules Check violation from kicad-cli ERC."""

    severity: str  # "error" | "warning"
    message: str
    sheet: str = ""


@dataclass
class DRCViolation:
    """A Design Rules Check violation from kicad-cli DRC."""

    severity: str  # "error" | "warning"
    message: str
    layer: str = ""
    location: str = ""
    reported_uuid: str = ""


@dataclass
class ComponentPlacement:
    """A component's position on the PCB."""

    designator: str
    x_mm: float
    y_mm: float
    layer: str
    rotation_deg: float


@dataclass
class LayerInfo:
    """A single PCB layer."""

    name: str
    layer_type: str = ""  # "copper", "dielectric", "soldermask", etc.
    thickness_mm: float = 0.0


@dataclass
class PCBStackup:
    """PCB layer stackup information."""

    layers: list[LayerInfo] = field(default_factory=list)
    layer_count: int = 0
    thickness_mm: float = 0.0


@dataclass
class Component:
    """A component on a schematic sheet."""

    name: str = ""
    designator: str = ""
    value: str = ""
    sheet: str = ""


@dataclass
class SchematicSheet:
    """A single schematic sheet."""

    name: str
    components: list[Component] = field(default_factory=list)


@dataclass
class Net:
    """A logical net connecting multiple component pins."""

    name: str
    connections: list[tuple[str, str]] = field(
        default_factory=list
    )  # [(designator, pin_or_net), ...]


@dataclass
class BOMEntry:
    """A bill-of-materials entry for one component."""

    designator: str
    value: str = ""
    lcsc_part: str = ""
    manufacturer: str = ""
    mpn: str = ""
    description: str = ""
    datasheet_url: str = ""
    footprint: str = ""
    jlcpcb_class: str = ""
    attrs: dict[str, str] = field(default_factory=dict)
    quantity: int = 1


@dataclass
class ReviewerFinding:
    """A single finding from a review agent."""

    severity: str  # "critical" | "warning" | "info" | "recommendation"
    category: str
    title: str
    description: str
    component: Optional[str] = None
    datasheet_ref: Optional[str] = None


@dataclass
class ReviewerResult:
    """Complete result from one review agent."""

    agent_name: str
    summary: str
    findings: list[ReviewerFinding] = field(default_factory=list)
    raw_output: str = ""


@dataclass
class ReviewContext:
    """Full context passed to review agents."""

    project_name: str
    sheets: list[SchematicSheet] = field(default_factory=list)
    nets: list[Net] = field(default_factory=list)
    bom: list[BOMEntry] = field(default_factory=list)
    datasheet_texts: dict[str, str] = field(default_factory=dict)
    erc_violations: list[ERCViolation] = field(default_factory=list)
    drc_violations: list[DRCViolation] = field(default_factory=list)
    placements: list[ComponentPlacement] = field(default_factory=list)
    stackup: Optional[PCBStackup] = None
