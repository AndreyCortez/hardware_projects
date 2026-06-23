"""KiCad project reader via kicad-cli.

Extracts netlist, BOM, ERC/DRC violations, component positions,
and PCB stackup from KiCad projects.
Relies on kicad-cli being installed on the system.
"""

from pathlib import Path
from typing import Optional, Any

from .models import Net, BOMEntry, ERCViolation, DRCViolation, ComponentPlacement, LayerInfo, PCBStackup


# ─── Minimal S-expression parser ──────────────────────────────


def _sexpr_tokenize(text: str) -> list[str]:
    tokens: list[str] = []
    i = 0
    while i < len(text):
        ch = text[i]
        if ch in "()":
            tokens.append(ch)
            i += 1
        elif ch in " \t\n\r":
            i += 1
        elif ch == '"':
            j = i + 1
            while j < len(text) and text[j] != '"':
                if text[j] == "\\":
                    j += 1
                j += 1
            tokens.append(text[i + 1 : j])
            i = j + 1 if j < len(text) else j
        else:
            j = i
            while j < len(text) and text[j] not in "() \t\n\r":
                j += 1
            tokens.append(text[i:j])
            i = j
    return tokens


def _parse_sexpr(tokens: list[str], start: int) -> tuple[Any, int]:
    """Parse an S-expression from token list, return (value, next_index)."""
    if start >= len(tokens):
        return ("", start)
    if tokens[start] == "(":
        items: list[Any] = []
        i = start + 1
        while i < len(tokens) and tokens[i] != ")":
            val, i = _parse_sexpr(tokens, i)
            items.append(val)
        return (items, i + 1)
    elif tokens[start] == ")":
        return ("", start + 1)
    else:
        # Atom (string or number)
        val: Any = tokens[start]
        # Try number
        try:
            if "." in val:
                val = float(val)
            else:
                val = int(val)
        except ValueError:
            pass
        return (val, start + 1)


def parse_sexpr(text: str) -> list[Any]:
    """Parse S-expression text into a nested Python list."""
    tokens = _sexpr_tokenize(text)
    result, _ = _parse_sexpr(tokens, 0)
    return result if isinstance(result, list) else [result]


def _find_kv(key: str, items: list[Any]) -> Optional[Any]:
    """Find (key value) pair in a list of lists."""
    for item in items:
        if isinstance(item, list) and len(item) >= 2 and item[0] == key:
            return item[1]
    return None


# ─── Netlist parsing ──────────────────────────────────────────


def parse_kicad_netlist(text: str) -> list[Net]:
    """Parse kicad sexpr netlist format into Net objects."""
    sexpr = parse_sexpr(text)
    if not isinstance(sexpr, list) or not sexpr:
        return []

    # Find (export ...) top-level
    export = sexpr[0] if isinstance(sexpr[0], list) and sexpr[0][0] == "export" else sexpr
    # Find (nets ...) section
    nets_section = None
    for item in export:
        if isinstance(item, list) and item[0] == "nets":
            nets_section = item
            break
    if not nets_section:
        return []

    nets: list[Net] = []
    for item in nets_section[1:]:
        if not isinstance(item, list) or item[0] != "net":
            continue
        net_name = ""
        connections: list[tuple[str, str]] = []
        for child in item[1:]:
            if isinstance(child, list):
                if child[0] == "name":
                    net_name = str(child[1]) if len(child) > 1 else ""
                elif child[0] == "node" and len(child) >= 3:
                    # (node (ref R1) (pin 2))  -> child[1] = ['ref', 'R1']
                    ref_node = child[1]
                    pin_node = child[2]
                    ref = str(ref_node[1]) if isinstance(ref_node, list) and len(ref_node) > 1 else ""
                    pin = str(pin_node[1]) if isinstance(pin_node, list) and len(pin_node) > 1 else ""
                    connections.append((ref, pin))
        if net_name and connections:
            nets.append(Net(name=net_name, connections=connections))

    return nets


# ─── BOM parsing ──────────────────────────────────────────────


def parse_kicad_bom_csv(text: str) -> list[BOMEntry]:
    """Parse KiCad BOM CSV output (default format)."""
    import csv
    import io

    reader = csv.reader(io.StringIO(text))
    entries: list[BOMEntry] = []
    headers: list[str] = []
    for row in reader:
        if not row:
            continue
        if not headers:
            headers = [h.strip() for h in row]
            continue
        row_data = {headers[i]: row[i].strip() if i < len(row) else "" for i in range(len(headers))}
        ref = row_data.get("Refs", "") or row_data.get("Reference", "")
        value = row_data.get("Value", "")
        footprint = row_data.get("Footprint", "")
        if not ref:
            continue
        # Refs pipe-separated from --ref-delimiter, create one entry per ref
        refs = [r.strip() for r in ref.split("|") if r.strip()]
        for r in refs:
            entries.append(BOMEntry(designator=r, value=value, footprint=footprint))
    return entries


# ─── ERC ──────────────────────────────────────────────────────


def run_erc(kicad_sch: Path) -> list[ERCViolation]:
    """Run kicad-cli ERC and parse JSON output."""
    import json
    import subprocess
    import sys
    import tempfile

    with tempfile.NamedTemporaryFile(suffix=".json", delete=False, mode="w") as f:
        out_path = f.name
    try:
        result = subprocess.run(
            ["kicad-cli", "sch", "erc", "--format", "json", "--output", out_path, str(kicad_sch)],
            capture_output=True, text=True, timeout=120,
        )
    except FileNotFoundError:
        print("kicad-cli not found.", file=sys.stderr); return []
    except subprocess.TimeoutExpired:
        print("kicad-cli ERC timed out.", file=sys.stderr); return []

    if result.returncode != 0:
        print(f"kicad-cli ERC error: {result.stderr.strip()}", file=sys.stderr)
        Path(out_path).unlink(missing_ok=True); return []

    try:
        data = json.loads(Path(out_path).read_text())
    except json.JSONDecodeError:
        return []
    finally:
        Path(out_path).unlink(missing_ok=True)

    erc_violations: list[ERCViolation] = []
    for sheet in data.get("sheets", []):
        sheet_path = sheet.get("path", "")
        for v in sheet.get("violations", []):
            erc_violations.append(ERCViolation(
                severity=v.get("severity", "error"),
                message=v.get("description", ""),
                sheet=sheet_path,
            ))
    return erc_violations


# ─── DRC ──────────────────────────────────────────────────────


def run_drc(pcb_path: Path) -> list[DRCViolation]:
    """Run kicad-cli DRC with schematic parity check, parse JSON output."""
    import json
    import subprocess
    import sys
    import tempfile

    with tempfile.NamedTemporaryFile(suffix=".json", delete=False, mode="w") as f:
        out_path = f.name
    try:
        result = subprocess.run(
            ["kicad-cli", "pcb", "drc", "--format", "json", "--schematic-parity", "--output", out_path, str(pcb_path)],
            capture_output=True, text=True, timeout=120,
        )
    except FileNotFoundError:
        print("kicad-cli not found.", file=sys.stderr); return []
    except subprocess.TimeoutExpired:
        print("kicad-cli DRC timed out.", file=sys.stderr); return []

    if result.returncode != 0:
        print(f"kicad-cli DRC error: {result.stderr.strip()}", file=sys.stderr)
        Path(out_path).unlink(missing_ok=True); return []

    try:
        data = json.loads(Path(out_path).read_text())
    except json.JSONDecodeError:
        return []
    finally:
        Path(out_path).unlink(missing_ok=True)

    return [
        DRCViolation(
            severity=v.get("severity", "error"), message=v.get("description", ""),
            layer="", location="",
        )
        for v in data.get("violations", [])
    ]


# ─── Component positions ──────────────────────────────────────


def extract_positions(pcb_path: Path) -> list[ComponentPlacement]:
    """Run kicad-cli to extract component position file (CSV, mm)."""
    import csv
    import io
    import subprocess
    import sys
    import tempfile

    with tempfile.NamedTemporaryFile(suffix=".csv", delete=False, mode="w") as f:
        out_path = f.name
    try:
        result = subprocess.run(
            ["kicad-cli", "pcb", "export", "pos", "--format", "csv", "--units", "mm",
             "--output", out_path, str(pcb_path)],
            capture_output=True, text=True, timeout=60,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return []

    if result.returncode != 0:
        Path(out_path).unlink(missing_ok=True); return []

    text = Path(out_path).read_text()
    Path(out_path).unlink(missing_ok=True)

    placements: list[ComponentPlacement] = []
    for row in csv.DictReader(io.StringIO(text)):
        ref = row.get("Ref", row.get("Designator", "")).strip()
        if not ref:
            continue
        try:
            x = float(row.get("PosX", row.get("X", "0")) or "0")
            y = float(row.get("PosY", row.get("Y", "0")) or "0")
            rot = float(row.get("Rot", row.get("Rotation", "0")) or "0")
        except ValueError:
            continue
        placements.append(ComponentPlacement(
            designator=ref, x_mm=x, y_mm=y,
            layer=row.get("Side", row.get("Layer", "")).strip(),
            rotation_deg=rot,
        ))
    return placements


# ─── PCB stackup ──────────────────────────────────────────────


def parse_pcb_stackup(pcb_path: Path) -> Optional[PCBStackup]:
    """Parse PCB layer stackup from .kicad_pcb S-expression."""
    if not pcb_path.exists():
        return None
    sexpr = parse_sexpr(pcb_path.read_text())
    if not isinstance(sexpr, list):
        return None
    board = sexpr[0] if sexpr and isinstance(sexpr[0], list) and sexpr[0][0] == "board" else sexpr

    # Find (layers ...) section — _find_kv won't work here (it returns item[1] only)
    def _find_section(key: str, items: list) -> Optional[list]:
        for item in items:
            if isinstance(item, list) and len(item) >= 1 and item[0] == key:
                return item
        return None

    layers_sec = _find_section("layers", board)
    if not layers_sec:
        gen = _find_section("general", board)
        if isinstance(gen, list):
            layers_sec = _find_section("layers", gen)

    info_layers: list[LayerInfo] = []
    total = 0.0

    if layers_sec:
        # layers_sec = ["layers", [id, "name", "type", ...], [id, "name", "type", ...], ...]
        for entry in layers_sec[1:]:
            if not isinstance(entry, list) or len(entry) < 2:
                continue
            name = str(entry[1]) if len(entry) > 1 else f"Layer_{entry[0]}"
            lt = str(entry[2]) if len(entry) > 2 else ""
            info_layers.append(LayerInfo(name=name, layer_type=lt))

    # Try board thickness from (general (thickness ...))
    gen = _find_section("general", board)
    if gen:
        thick_kv = _find_kv("thickness", gen)
        if isinstance(thick_kv, (int, float)):
            total = thick_kv

    if not info_layers:
        return None
    return PCBStackup(layers=info_layers, layer_count=len(info_layers), thickness_mm=round(total, 4))


# ─── KiCad project discovery ──────────────────────────────────


def find_pcb_file(sch_path: Path) -> Optional[Path]:
    """Find the .kicad_pcb file matching a .kicad_sch path."""
    candidate = sch_path.with_suffix(".kicad_pcb")
    if candidate.exists():
        return candidate
    pro = sch_path.with_suffix(".kicad_pro")
    if pro.exists():
        candidate = pro.with_suffix(".kicad_pcb")
        if candidate.exists():
            return candidate
    return None


def find_root_sheet(path: Path) -> Optional[Path]:
    """Find the root .kicad_sch file in a KiCad project directory.

    Prefers file matching project name (.kicad_pro stem), otherwise
    picks the first .kicad_sch found.
    """
    if path.is_file():
        if path.suffix == ".kicad_sch":
            return path
        # Could be .kicad_pro - look for matching .kicad_sch
        if path.suffix == ".kicad_pro":
            candidate = path.with_suffix(".kicad_sch")
            return candidate if candidate.exists() else None
        return None

    # Directory search
    sch_files = list(path.glob("*.kicad_sch"))
    if not sch_files:
        return None

    # Check for .kicad_pro matching
    pro_files = list(path.glob("*.kicad_pro"))
    if pro_files:
        stem = pro_files[0].stem
        for sf in sch_files:
            if sf.stem == stem:
                return sf

    return sch_files[0]


# ─── High-level extraction ────────────────────────────────────


def extract_nets_from_kicad(kicad_sch: Path) -> list[Net]:
    """Run kicad-cli to extract netlist from a .kicad_sch file."""
    import subprocess
    import sys
    import tempfile

    with tempfile.NamedTemporaryFile(suffix=".net", delete=False, mode="w") as f:
        out_path = f.name

    try:
        cmd = [
            "kicad-cli", "sch", "export", "netlist",
            "--format", "kicadsexpr",
            "--output", out_path,
            str(kicad_sch),
        ]
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    except FileNotFoundError:
        print("kicad-cli not found. Install KiCad to use this feature.", file=sys.stderr)
        return []
    except subprocess.TimeoutExpired:
        print("kicad-cli timed out exporting netlist.", file=sys.stderr)
        return []

    if result.returncode != 0:
        print(f"kicad-cli error: {result.stderr.strip()}", file=sys.stderr)
        return []

    text = Path(out_path).read_text()
    Path(out_path).unlink(missing_ok=True)
    return parse_kicad_netlist(text)


def extract_bom_from_kicad(kicad_sch: Path) -> list[BOMEntry]:
    """Run kicad-cli to extract BOM from a .kicad_sch file."""
    import subprocess
    import sys
    import tempfile

    with tempfile.NamedTemporaryFile(suffix=".csv", delete=False, mode="w") as f:
        out_path = f.name

    try:
        cmd = [
            "kicad-cli", "sch", "export", "bom",
            "--ref-delimiter", "|",
            "--output", out_path,
            str(kicad_sch),
        ]
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    except FileNotFoundError:
        return []
    except subprocess.TimeoutExpired:
        return []

    if result.returncode != 0:
        return []

    text = Path(out_path).read_text()
    Path(out_path).unlink(missing_ok=True)
    return parse_kicad_bom_csv(text)


def get_project_name_from_kicad(kicad_pro: Path) -> str:
    """Read project name from .kicad_pro file (JSON)."""
    if not kicad_pro.exists():
        return kicad_pro.stem
    import json
    try:
        data = json.loads(kicad_pro.read_text())
        return data.get("meta", {}).get("title", kicad_pro.stem)
    except (json.JSONDecodeError, KeyError):
        return kicad_pro.stem
