"""CLI interface for the Hardware Review Framework (KiCad-only)."""

from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from hrf.extract.kicad import (
    find_root_sheet,
    find_pcb_file,
    extract_nets_from_kicad,
    extract_bom_from_kicad,
    get_project_name_from_kicad,
    run_erc,
    run_drc,
    extract_positions,
    parse_pcb_stackup,
)
from hrf.datasheet.cache import DatasheetCache
from hrf.datasheet.fetcher import DatasheetFetcher
from hrf.datasheet.text_extractor import extract_text_from_pdf
from hrf.llm.config import get_llm, load_llm_config
from hrf.extract.models import ReviewContext
from hrf.orchestrator.pipeline import run_review, list_available_agents
from hrf.orchestrator.report import generate_report

app = typer.Typer(
    name="hrf",
    help="Hardware Review Framework - AI-assisted review for KiCad projects",
)
console = Console()
CACHE_DIR = Path(__file__).parent.parent.parent.parent / "cache"


def _get_cache() -> DatasheetCache:
    return DatasheetCache(CACHE_DIR / "datasheets")


def _resolve_project(path: str) -> Path:
    """Resolve project path relative to CWD or framework root."""
    p = Path(path)
    if p.exists():
        return p
    cwd = Path.cwd()
    p2 = cwd / path
    if p2.exists():
        return p2
    hrf_root = Path(__file__).parent.parent.parent.parent
    p3 = hrf_root / path
    if p3.exists():
        return p3
    raise FileNotFoundError(f"Project not found: {path}")


# ─── BOM command ──────────────────────────────────────────────

@app.command()
def bom(
    project: str = typer.Argument(
        ..., help="Path to .kicad_sch, .kicad_pro, or KiCad project directory"
    ),
):
    """Show Bill of Materials from a KiCad project."""
    try:
        path = _resolve_project(project)
    except FileNotFoundError as e:
        console.print(f"[red]Error:[/] {e}")
        raise typer.Exit(1)

    kicad_sch = find_root_sheet(path)
    if not kicad_sch:
        console.print("[red]Error:[/] No .kicad_sch file found.")
        raise typer.Exit(1)
    entries = extract_bom_from_kicad(kicad_sch)

    tbl = Table(title=f"Bill of Materials ({len(entries)} entries)")
    tbl.add_column("Designator", style="cyan")
    tbl.add_column("Value", style="green")
    tbl.add_column("Footprint", style="magenta")

    for e in entries:
        tbl.add_row(
            e.designator or "-",
            e.value[:30] if e.value else "-",
            e.footprint[:20] if e.footprint else "-",
        )
    console.print(tbl)


# ─── Netlist command ──────────────────────────────────────────

@app.command()
def netlist(
    project: str = typer.Argument(
        ..., help="Path to .kicad_sch, .kicad_pro, or KiCad project directory"
    ),
):
    """Show extracted netlist from a KiCad project."""
    try:
        path = _resolve_project(project)
    except FileNotFoundError as e:
        console.print(f"[red]Error:[/] {e}")
        raise typer.Exit(1)

    kicad_sch = find_root_sheet(path)
    if not kicad_sch:
        console.print("[red]Error:[/] No .kicad_sch file found.")
        raise typer.Exit(1)
    nets = extract_nets_from_kicad(kicad_sch)

    console.print(f"[bold cyan]Nets found:[/] {len(nets)}\n")
    for net in nets:
        cons_str = ", ".join(
            f"[green]{des}[/]#[yellow]{pin}[/]"
            if pin
            else f"[green]{des}[/]"
            for des, pin in net.connections
        )
        console.print(f"  [cyan]{net.name}[/] -> {cons_str}")


# ─── Check command (ERC + DRC) ────────────────────────────────

@app.command()
def check(
    project: str = typer.Argument(
        ..., help="Path to .kicad_sch, .kicad_pro, or KiCad project directory"
    ),
):
    """Run ERC (schematic) and DRC (PCB) checks."""
    try:
        path = _resolve_project(project)
    except FileNotFoundError as e:
        console.print(f"[red]Error:[/] {e}")
        raise typer.Exit(1)

    kicad_sch = find_root_sheet(path)
    if not kicad_sch:
        console.print("[red]Error:[/] No .kicad_sch file found.")
        raise typer.Exit(1)

    # ERC
    console.print("[bold cyan]ERC — Electrical Rules Check[/]")
    erc_violations = run_erc(kicad_sch)
    if not erc_violations:
        console.print("  [green]No violations found.[/]")
    else:
        tbl = Table(title=f"ERC Violations ({len(erc_violations)})")
        tbl.add_column("Severity", style="yellow")
        tbl.add_column("Sheet", style="cyan")
        tbl.add_column("Message")
        for v in erc_violations:
            sev_style = "[red]" if v.severity == "error" else "[yellow]"
            tbl.add_row(f"{sev_style}{v.severity}[/]", v.sheet[:20], v.message[:80])
        console.print(tbl)

    # DRC
    console.print()
    console.print("[bold cyan]DRC — Design Rules Check[/]")
    pcb_path = find_pcb_file(kicad_sch)
    if not pcb_path:
        console.print("  [yellow]No .kicad_pcb file found. Skipping DRC.[/]")
    else:
        drc_violations = run_drc(pcb_path)
        if not drc_violations:
            console.print("  [green]No violations found.[/]")
        else:
            tbl = Table(title=f"DRC Violations ({len(drc_violations)})")
            tbl.add_column("Severity", style="yellow")
            tbl.add_column("Layer", style="cyan")
            tbl.add_column("Message")
            for v in drc_violations:
                sev_style = "[red]" if v.severity == "error" else "[yellow]"
                tbl.add_row(f"{sev_style}{v.severity}[/]", v.layer[:15], v.message[:80])
            console.print(tbl)


# ─── Layout command (positions + stackup) ─────────────────────

@app.command()
def layout(
    project: str = typer.Argument(
        ..., help="Path to .kicad_sch, .kicad_pro, or KiCad project directory"
    ),
):
    """Show PCB component positions and layer stackup."""
    try:
        path = _resolve_project(project)
    except FileNotFoundError as e:
        console.print(f"[red]Error:[/] {e}")
        raise typer.Exit(1)

    kicad_sch = find_root_sheet(path)
    if not kicad_sch:
        console.print("[red]Error:[/] No .kicad_sch file found.")
        raise typer.Exit(1)

    pcb_path = find_pcb_file(kicad_sch)
    if not pcb_path:
        console.print("[red]Error:[/] No .kicad_pcb file found for this project.")
        console.print("Import the PCB into KiCad first.")
        raise typer.Exit(1)

    # Positions
    console.print("[bold cyan]Component Placements[/]")
    placements = extract_positions(pcb_path)
    if not placements:
        console.print("  [yellow]No placements found or position export failed.[/]")
    else:
        tbl = Table(title=f"Placements ({len(placements)})")
        tbl.add_column("Ref", style="cyan")
        tbl.add_column("X (mm)", justify="right")
        tbl.add_column("Y (mm)", justify="right")
        tbl.add_column("Layer")
        tbl.add_column("Rotation", justify="right")
        for p in placements:
            layer_style = "[green]" if p.layer.lower() in ("top", "front", "f.cu") else "[magenta]"
            tbl.add_row(p.designator, f"{p.x_mm:.2f}", f"{p.y_mm:.2f}",
                        f"{layer_style}{p.layer}[/]", f"{p.rotation_deg:.1f}°")
        console.print(tbl)

    # Stackup
    console.print()
    console.print("[bold cyan]Layer Stackup[/]")
    stackup = parse_pcb_stackup(pcb_path)
    if not stackup:
        console.print("  [yellow]Could not parse layer stackup.[/]")
    else:
        tbl = Table(title=f"Stackup ({stackup.layer_count} layers, ~{stackup.thickness_mm:.3f} mm)")
        tbl.add_column("Layer", style="cyan")
        tbl.add_column("Type")
        tbl.add_column("Thickness (mm)", justify="right")
        for l in stackup.layers:
            thick_str = f"{l.thickness_mm:.3f}" if l.thickness_mm else "-"
            tbl.add_row(l.name, l.layer_type, thick_str)
        console.print(tbl)


# ─── Review command ───────────────────────────────────────────

def _build_review_context(path: Path, with_datasheets: bool) -> ReviewContext:
    """Build ReviewContext from a KiCad project path."""
    kicad_sch = find_root_sheet(path)
    if not kicad_sch:
        raise FileNotFoundError(f"No .kicad_sch found at {path}")

    nets = extract_nets_from_kicad(kicad_sch)
    bom = extract_bom_from_kicad(kicad_sch)
    pro_file = kicad_sch.with_suffix(".kicad_pro")
    project_name = (
        get_project_name_from_kicad(pro_file) if pro_file.exists() else kicad_sch.stem
    )

    datasheet_texts: dict[str, str] = {}
    if with_datasheets:
        cache = _get_cache()
        for entry in cache.list_all():
            text = cache.get_text(entry.lcsc_id)
            if text:
                datasheet_texts[entry.lcsc_id] = text

    # ponytail: PCB data appended if .kicad_pcb exists
    placements = []
    stackup = None
    pcb = find_pcb_file(kicad_sch)
    if pcb:
        placements = extract_positions(pcb)
        stackup = parse_pcb_stackup(pcb)

    return ReviewContext(
        project_name=project_name,
        nets=nets,
        bom=bom,
        datasheet_texts=datasheet_texts,
        placements=placements,
        stackup=stackup,
    )


@app.command()
def review(
    project: str = typer.Argument(
        ..., help="Path to .kicad_sch, .kicad_pro, or KiCad project directory"
    ),
    agents: str = typer.Option(
        "schematic,bom",
        "--agents",
        "-a",
        help="Comma-separated agents to run",
    ),
    with_datasheets: bool = typer.Option(
        False,
        "--with-datasheets",
        "-d",
        help="Include cached datasheet text as context",
    ),
    output: str = typer.Option(
        "",
        "--output",
        "-o",
        help="Save report to file path",
    ),
):
    """Run AI-powered hardware design review on a KiCad project."""
    try:
        path = _resolve_project(project)
    except FileNotFoundError as e:
        console.print(f"[red]Error:[/] {e}")
        raise typer.Exit(1)

    config_path = CACHE_DIR.parent / "config.yaml"
    llm_config = load_llm_config(config_path)
    if not llm_config.api_key:
        console.print("[red]Error:[/] No API key configured.")
        console.print("Set with: hrf config --provider deepseek --api-key sk-...")
        raise typer.Exit(1)

    agent_list = [a.strip() for a in agents.split(",") if a.strip()]
    available = list_available_agents()
    invalid = [a for a in agent_list if a not in available]
    if invalid:
        console.print(f"[red]Error:[/] Unknown agents: {invalid}")
        console.print(f"Available: {available}")
        raise typer.Exit(1)

    console.print(f"[bold cyan]Reviewing:[/] {path}")
    console.print(f"[cyan]Agents:[/] {', '.join(agent_list)}")
    console.print(f"[cyan]Datasheets:[/] {'Yes' if with_datasheets else 'No'}")
    console.print()

    context = _build_review_context(path, with_datasheets)

    llm = get_llm(config_path)
    import asyncio

    with console.status("[bold green]Running review agents...") as status:
        results = asyncio.run(run_review(context, llm, agent_list))

    report = generate_report(context.project_name, results, agent_list)

    if output:
        out_path = Path(output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(report)
        console.print(f"[green]Report saved to:[/] {out_path}")
    else:
        console.print(report)

    total_findings = sum(len(r.findings) for r in results)
    console.print()
    console.print("[bold]Summary:[/]")
    for r in results:
        n = len(r.findings)
        sev_count = {"critical": 0, "warning": 0, "info": 0, "recommendation": 0}
        for f in r.findings:
            sev = f.severity if f.severity in sev_count else "info"
            sev_count[sev] += 1
        parts = [f"[cyan]{r.agent_name}[/]: {n} findings"]
        if sev_count["critical"]:
            parts.append(f"[red]{sev_count['critical']} critical[/]")
        if sev_count["warning"]:
            parts.append(f"[yellow]{sev_count['warning']} warnings[/]")
        console.print("  " + " | ".join(parts))


# ─── Config command ───────────────────────────────────────────

@app.command()
def config(
    provider: str = typer.Option("", "--provider", "-p", help="LLM provider"),
    api_key: str = typer.Option("", "--api-key", "-k", help="API key"),
    model: str = typer.Option("", "--model", "-m", help="Model name"),
    show: bool = typer.Option(False, "--show", "-s", help="Show current config"),
):
    """Configure LLM provider settings."""
    import yaml

    config_path = CACHE_DIR.parent / "config.yaml"

    if show:
        if config_path.exists():
            cfg = yaml.safe_load(config_path.read_text()) or {}
            console.print("[bold]Current config:[/]")
            for k, v in cfg.items():
                if "key" in k.lower():
                    v = f"{v[:8]}...{v[-4:]}" if len(v) > 12 else "***"
                console.print(f"  {k}: {v}")
        else:
            console.print("[yellow]No config file found.[/]")
        return

    if not provider:
        console.print("[red]Error:[/] --provider is required")
        console.print("Example: hrf config --provider deepseek --api-key sk-...")
        return

    cfg = {}
    if config_path.exists():
        cfg = yaml.safe_load(config_path.read_text()) or {}

    cfg["llm"] = cfg.get("llm", {})
    cfg["llm"]["provider"] = provider
    if api_key:
        cfg["llm"]["api_key"] = api_key
    if model:
        cfg["llm"]["model"] = model

    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(yaml.dump(cfg, default_flow_style=False))
    console.print(f"[green]Config saved to {config_path}[/]")


# ─── Ask command ──────────────────────────────────────────────

@app.command()
def ask(
    question: str = typer.Argument(..., help="Question to ask the LLM"),
    project: str = typer.Option("", "--project", "-p", help="Optional KiCad project path for context"),
):
    """Ask a question to the configured LLM."""
    config_path = CACHE_DIR.parent / "config.yaml"
    llm_config = load_llm_config(config_path)
    if not llm_config.api_key:
        console.print("[red]Error:[/] No API key configured.")
        console.print("Set with: hrf config --provider deepseek --api-key sk-...")
        raise typer.Exit(1)

    llm = get_llm(config_path)
    context = ""

    if project:
        try:
            p = _resolve_project(project)
            kicad_sch = find_root_sheet(p)
            if kicad_sch:
                pro_file = kicad_sch.with_suffix(".kicad_pro")
                name = (
                    get_project_name_from_kicad(pro_file)
                    if pro_file.exists()
                    else kicad_sch.stem
                )
                bom = extract_bom_from_kicad(kicad_sch)
                nets = extract_nets_from_kicad(kicad_sch)
                context = f"Project: {name}\n"
                context += f"Components: {len(bom)}\n"
                context += f"Nets: {len(nets)}\n"
        except FileNotFoundError as e:
            console.print(f"[yellow]Warning:[/] {e}")

    prompt = f"{context}\n\nQuestion: {question}" if context else question

    import asyncio
    try:
        response = asyncio.run(
            llm.generate_with_system(
                "You are a hardware engineering assistant. Answer concisely and accurately.",
                prompt,
            )
        )
        console.print(response)
    except Exception as e:
        console.print(f"[red]Error:[/] {e}")


# ─── Datasheet commands ───────────────────────────────────────

ds_app = typer.Typer(help="Manage datasheet cache")
app.add_typer(ds_app, name="datasheet")


@ds_app.command("list")
def datasheet_list():
    """List cached datasheets."""
    cache = _get_cache()
    entries = cache.list_all()
    if not entries:
        console.print("[yellow]No cached datasheets.[/]")
        return
    tbl = Table(title=f"Cached Datasheets ({len(entries)})")
    tbl.add_column("LCSC ID", style="cyan")
    tbl.add_column("File", style="green")
    tbl.add_column("Extracted", style="yellow")
    tbl.add_column("Downloaded", style="white")
    for e in entries[:20]:
        tbl.add_row(
            e.lcsc_id,
            Path(e.file_path).name,
            "Yes" if e.text_extracted else "No",
            e.downloaded_at[:19],
        )
    console.print(tbl)


@ds_app.command("fetch")
def datasheet_fetch(
    urls: list[str] = typer.Argument(
        ..., help="Datasheet URL(s) to download"
    ),
    force: bool = typer.Option(False, "--force", "-f", help="Re-download existing"),
):
    """Download datasheets from URLs and cache them."""
    cache = _get_cache()
    fetcher = DatasheetFetcher(cache)
    success = 0
    failed = 0
    for url in urls:
        result = fetcher.fetch(url, force=force)
        if result:
            console.print(f"  [green]OK[/] {result.name}")
            success += 1
        else:
            console.print(f"  [red]FAIL[/] {url[:60]}...")
            failed += 1
    console.print(f"\n[bold]Result:[/] {success} OK, {failed} failed")
    fetcher.close()


@ds_app.command("extract")
def datasheet_extract():
    """Extract text from all cached datasheets."""
    cache = _get_cache()
    entries = cache.list_all()
    success = 0
    for entry in entries:
        if entry.text_extracted:
            continue
        pdf_path = Path(entry.file_path)
        if not pdf_path.exists():
            continue
        console.print(f"  Extracting: {pdf_path.name}...")
        text = extract_text_from_pdf(pdf_path)
        if text.strip():
            cache.store_text(entry.lcsc_id, text)
            success += 1
            console.print(f"    [green]{len(text)} chars extracted[/]")
        else:
            console.print(f"    [yellow]No text extracted[/]")
    console.print(f"\n[bold]Done:[/] {success} datasheets processed")


@ds_app.command("status")
def datasheet_status():
    """Show datasheet cache status."""
    cache = _get_cache()
    stats = cache.get_stats()
    console.print(f"[bold]Datasheet Cache[/]")
    console.print(f"  Total cached: {stats['total']}")
    console.print(f"  With text extracted: {stats['with_text']}")


if __name__ == "__main__":
    app()
