"""Aftercare CLI — `aftercare {version,db-init,demo,eval,serve,worker}`."""

from __future__ import annotations

import typer
from rich.console import Console
from rich.table import Table

from aftercare import __version__
from aftercare.config import get_settings
from aftercare.config.logging import configure_logging

app = typer.Typer(add_completion=False, help="Aftercare — post-purchase resolution agent.")
console = Console()


@app.command()
def version() -> None:
    """Print the version."""
    console.print(f"aftercare {__version__}")


@app.command("db-init")
def db_init() -> None:
    """Create the database (if missing) and all tables."""
    from aftercare.db.bootstrap import create_all, ensure_database

    created = ensure_database()
    create_all()
    console.print(f"[green]database ready[/green] (created={created})")


@app.command()
def demo(
    reset: bool = typer.Option(
        True,
        "--reset/--keep",
        help="Rebuild the schema for a clean, reproducible run (default). --keep preserves existing data.",
    ),
) -> None:
    """Seed a synthetic store + cases, then resolve every case end-to-end."""
    configure_logging()
    settings = get_settings()
    from sqlalchemy import select

    import aftercare.models  # noqa: F401 - register all tables before drop/create
    from aftercare.agent.runner import resolve_case
    from aftercare.db.base import Base
    from aftercare.db.bootstrap import create_all, ensure_database
    from aftercare.db.session import get_engine, session_scope
    from aftercare.models.case import Case
    from aftercare.models.tenant import Tenant
    from aftercare.synthetic.generator import seed_demo

    ensure_database()
    if reset:
        Base.metadata.drop_all(get_engine())
    create_all()

    with session_scope() as s:
        summary = seed_demo(s, settings)
    console.print(
        f"[seed] tenant=[bold]{summary['tenant_slug']}[/bold] "
        f"cases_created={summary['cases_created']} policy_clauses={summary['policy_clauses']}"
    )

    table = Table(title="Aftercare — resolutions", show_lines=False)
    for col in ("case", "intent", "action", "route", "cite", "refund avoided", "confidence"):
        table.add_column(col)

    with session_scope() as s:
        tenant = s.scalars(select(Tenant).where(Tenant.slug == summary["tenant_slug"])).first()
        new_cases = list(
            s.scalars(select(Case).where(Case.tenant_id == tenant.id, Case.status == "new").order_by(Case.created_at))
        )
        for case in new_cases:
            result = resolve_case(s, case.id)
            res = result.scope.resolution
            route_color = "green" if result.route == "auto" else "yellow"
            avoided = f"${res.refund_avoided_usd:.0f}" if res and res.refund_avoided_usd else "—"
            table.add_row(
                case.scope_json.get("order_state", {}).get("external_order_id", str(case.id)[:8]),
                result.scope.intent.value,
                res.action.value if res else "—",
                f"[{route_color}]{result.route}[/{route_color}]",
                (res.cited_clause_ref if res and res.cited_clause_ref else "—"),
                avoided,
                f"{result.scope.confidence:.2f}",
            )

    console.print(table)
    console.print(
        f"\n[bold]done[/bold] — run [cyan]aftercare eval[/cyan] for metrics, "
        f"or [cyan]aftercare serve[/cyan] then open {settings.app_base_url}"
    )


@app.command()
def eval() -> None:  # noqa: A001 - command name
    """Backtest the agent over labeled synthetic cases and print metrics."""
    configure_logging()
    settings = get_settings()
    from aftercare.db.session import session_scope
    from aftercare.eval.harness import run_eval

    with session_scope() as s:
        metrics, records = run_eval(s, settings.demo_brand_slug)

    table = Table(title="Aftercare — eval metrics (synthetic-v1)")
    table.add_column("metric")
    table.add_column("value", justify="right")
    for k, v in metrics.items():
        table.add_row(k, f"{v}")
    console.print(table)

    # Abuse detection is the margin channel: perfect recall, zero false flags, and
    # a positive gap between the weakest abuser and the strongest legit customer.
    if metrics["abuse_recall"] < 1.0:
        console.print(f"[red]ABUSE RECALL MISS: {metrics['abuse_recall']}[/red]")
    elif metrics["false_abuse_flags"]:
        console.print(f"[red]FALSE ABUSE FLAGS: {metrics['false_abuse_flags']}[/red]")
    else:
        console.print(
            f"[green]abuse recall 1.0 with 0 false flags — separation margin "
            f"{metrics['abuse_separation_margin']}[/green] "
            f"[dim](weakest abuser score − strongest legit-customer score)[/dim]"
        )

    misses = [r["key"] for r in records if r["pred_route"] != r["gt_route"] or r["pred_action"] != r["gt_action"]]
    if misses:
        console.print(f"[yellow]cases differing from ground truth:[/yellow] {', '.join(misses)}")
    else:
        console.print("[green]all cases match ground truth[/green]")


@app.command()
def serve() -> None:
    """Run the FastAPI operator console."""
    import uvicorn

    settings = get_settings()
    uvicorn.run("aftercare.api.app:app", host=settings.app_host, port=settings.app_port, reload=False)


@app.command()
def worker() -> None:
    """Run an RQ worker (production async path)."""
    console.print("[yellow]worker mode: production async path. The demo resolves inline via `aftercare demo`.[/yellow]")


@app.command()
def mcp() -> None:
    """Expose the resolution engine over the Model Context Protocol (requires the [mcp] extra)."""
    try:
        from aftercare.mcp_server import mcp as server
    except ModuleNotFoundError:
        console.print(r"[red]MCP support is not installed.[/red] Install it with: pip install -e '.\[mcp]'")
        raise typer.Exit(code=1) from None
    console.print("[green]starting Aftercare MCP server[/green] (stdio) — tools: list_cases, get_case, check_abuse, …")
    server.run()


if __name__ == "__main__":
    app()
