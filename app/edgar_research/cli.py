# Entry point: .env first, before any app import reads its settings.
from app.shared.config import load_env, require_env

load_env()

import asyncio  # noqa: E402
import json
import logging
import os
from datetime import date
from pathlib import Path

import typer

from app.edgar_research.application.embedding_service import EmbeddingService
from app.edgar_research.application.ingestion_service import IngestionService
from app.edgar_research.application.reembed import reembed_ticker
from app.edgar_research.infrastructure.chunking.section_chunker import chunk_filing
from app.edgar_research.infrastructure.edgar.client import EdgarClient
from app.edgar_research.infrastructure.edgar.ticker_resolver import TickerResolver
from app.edgar_research.infrastructure.parsing.filing_parser import parse_filing
from app.edgar_research.infrastructure.queries.models import (
    CorpusSummaryRow,
    FilingDetail,
    FilingIssue,
    IncompleteFiling,
)
from app.edgar_research.infrastructure.repositories.chunk_repo import ChunkRepository
from app.edgar_research.infrastructure.repositories.db import close_pool, init_pool
from app.edgar_research.infrastructure.repositories.document_repo import (
    DocumentRepository,
)
from app.edgar_research.infrastructure.repositories.filing_repo import FilingRepository
from app.edgar_research.infrastructure.repositories.listed_security_repo import (
    ListedSecurityRepository,
)
from app.edgar_research.infrastructure.repositories.section_repo import (
    SectionRepository,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

app = typer.Typer()

# ----------------------- app command  -----------------------


@app.callback()
def main():
    """EDGAR RAG CLI."""


@app.command()
def fetch(
    ticker: str = typer.Argument(..., help="Stock ticker symbol"),
    form_type: str = typer.Option("10-K", "--type"),
    limit: int = 4,
    since_year: int | None = None,
):
    """Fetch recent filings of a given form type for a ticker."""
    asyncio.run(_fetch(ticker, form_type, limit, since_year))


@app.command(name="inspect-chunks")
def inspect_chunks(
    html_path: Path,
    form_type: str = typer.Option("10-K", "--type"),
    target_tokens: int = 600,
    overlap_tokens: int = 80,
    preview_chars: int = 400,
    show_first: int = 10,
    json_out: bool = False,
):
    """Parse and chunk one filing; print sections + sample chunks for review."""
    sections = parse_filing(html_path, form_type=form_type)
    chunks = chunk_filing(sections, target_tokens, overlap_tokens)

    if json_out:
        typer.echo(
            json.dumps(
                [
                    {
                        "section_path": c.section_path,
                        "chunk_index": c.chunk_index,
                        "token_count": c.token_count,
                        "content": c.content,
                    }
                    for c in chunks
                ],
                indent=2,
            )
        )
        return

    typer.echo(f"\nFiling: {html_path}")
    typer.echo(f"Sections detected: {len(sections)}")
    typer.echo(f"Chunks produced:   {len(chunks)}")
    if chunks:
        avg = sum(c.token_count for c in chunks) / len(chunks)
        mx = max(c.token_count for c in chunks)
        mn = min(c.token_count for c in chunks)
        typer.echo(f"Token stats:       min={mn}  avg={avg:.0f}  max={mx}\n")

    typer.echo("=== Section index ===")
    for s in sections:
        typer.echo(f"  [{s.order:>3}] {' > '.join(s.section_path)}")

    typer.echo(f"\n=== First {min(show_first, len(chunks))} chunks ===")
    for c in chunks[:show_first]:
        path = " > ".join(c.section_path)
        typer.echo(f"\n--- Chunk {c.chunk_index:04d}  ({c.token_count} tokens) ---")
        typer.echo(f"section: {path}")
        typer.echo("-" * 60)
        preview = c.content[:preview_chars]
        if len(c.content) > preview_chars:
            preview += "…"
        typer.echo(preview)


@app.command(name="ingest")
def ingest_cmd(
    ticker: str,
    form_type: str = typer.Option("10-K", "--type"),
    limit: int = typer.Option(4, "--limit"),
    since_year: int | None = typer.Option(None, "--since"),
    retry_failed: bool = typer.Option(
        False, "--retry-failed", help="Re-run filings a previous ingest marked FAILED."
    ),
):
    """Run the full ingestion pipeline for one ticker."""
    asyncio.run(_ingest(ticker, form_type, limit, since_year, retry_failed))


@app.command(name="reparse")
def reparse_cmd(accessions: list[str]):
    """Rebuild filings' sections, chunks and embeddings from their downloaded
    documents — after a parser fix, or to resume a filing reset by hand.
    Filings not in the corpus are skipped and listed at the end."""
    asyncio.run(_reparse(accessions))


@app.command(name="reembed")
def reembed_cmd(tickers: list[str]):
    """Re-embed every chunk of these tickers in place, under the company's SEC
    name. Needed after the embedding text changes: vectors from two versions
    are not comparable. Also stores the name on the security row."""
    asyncio.run(_reembed(tickers))


async def _reembed(tickers: list[str]) -> None:
    user_agent = require_env("EDGAR_USER_AGENT")
    cache_root = Path(os.environ.get("EDGAR_CACHE_DIR", "./data/edgar-cache"))
    resolver = TickerResolver(user_agent, cache_root / "company_tickers.json")
    securities = ListedSecurityRepository()
    await init_pool()
    try:
        embedder, repo = EmbeddingService(), ChunkRepository()
        for ticker in tickers:
            cik, name = await resolver.resolve(ticker), await resolver.company_name(ticker)
            if not cik or not name:
                raise typer.BadParameter(f"Unknown ticker: {ticker}")
            security = await securities.get_by_cik(cik)
            if security:
                await securities.upsert(security.model_copy(update={"name": name}))
            count = await reembed_ticker(ticker, name, embedder, repo)
            typer.echo(f"Re-embedded {count} chunks for {ticker.upper()} as {name!r}")
    finally:
        await close_pool()


@app.command(name="corpus-status")
def corpus_status_cmd(
    ticker: str | None = typer.Option(None, "--ticker", "-t"),
    verbose: bool = typer.Option(False, "--verbose", "-v"),
):
    """Print a summary of what's actually in the corpus."""
    asyncio.run(_corpus_status(ticker, verbose))


async def _fetch(ticker: str, form_type: str, limit: int, since_year: int | None) -> None:
    user_agent = require_env("EDGAR_USER_AGENT")  # "Wilson Ting wilson@example.com"
    cache_root = Path(os.environ.get("EDGAR_CACHE_DIR", "./data/edgar-cache"))

    resolver = TickerResolver(user_agent, cache_root / "company_tickers.json")
    cik = await resolver.resolve(ticker)
    if not cik:
        typer.echo(f"Unknown ticker: {ticker}", err=True)
        raise typer.Exit(1)
    typer.echo(f"{ticker.upper()} -> CIK {cik}")

    async with EdgarClient(user_agent, cache_root / "filings") as client:
        since = date(since_year, 1, 1) if since_year else None
        filings = await client.list_filings(cik, form_types=[form_type], since=since)
        filings = filings[:limit]
        typer.echo(f"Found {len(filings)} {form_type} filings:")
        for f in filings:
            typer.echo(f"  {f.filing_date}  {f.accession_number}  {f.primary_document}")

        for f in filings:
            path = await client.download_filing(cik, f)
            typer.echo(f"  cached at {path}  ({path.stat().st_size:,} bytes)")


async def _corpus_status(ticker: str | None, verbose: bool) -> None:
    from app.edgar_research.infrastructure.queries.corpus_status import (
        CorpusStatusQuery,
    )
    from app.edgar_research.infrastructure.repositories.db import close_pool, init_pool

    await init_pool()
    try:
        query = CorpusStatusQuery()
        summary = await query.summary(ticker)
        if not summary:
            typer.echo("Corpus is empty.")
            return

        _print_summary_table(summary)

        issues = await query.issues(ticker)
        if issues:
            _print_issues(issues)
        else:
            typer.echo("\n✓ No stuck or failed filings.")

        incomplete = await query.incomplete_filings(ticker)
        if incomplete:
            _print_incomplete(incomplete)
        else:
            typer.echo("✓ Every 10-K/10-Q has full risk factors, MD&A and financial statements.")

        if verbose:
            details = await query.per_filing(ticker)
            _print_per_filing(details)
    finally:
        await close_pool()


def _print_summary_table(rows: list[CorpusSummaryRow]) -> None:
    from datetime import datetime

    typer.echo(f"\nCorpus status — {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")

    header = (
        f"{'ticker':<8} {'filings':>7} {'earliest':>12} {'latest':>12} "
        f"{'embedded':>9} {'partial':>8} {'failed':>7} {'chunks':>9}"
    )
    typer.echo(header)
    typer.echo("─" * len(header))

    total_filings = total_chunks = 0
    for r in rows:
        line = (
            f"{r.ticker:<8} "
            f"{r.filings:>7} "
            f"{str(r.earliest or '—'):>12} "
            f"{str(r.latest or '—'):>12} "
            f"{r.embedded:>9} "
            f"{r.partial:>8} "
            f"{r.failed:>7} "
            f"{r.chunks:>9,}"
        )
        typer.echo(line)
        total_filings += r.filings
        total_chunks += r.chunks

    typer.echo("─" * len(header))
    typer.echo(f"Total: {len(rows)} securities, {total_filings} filings, {total_chunks:,} chunks")


def _print_issues(issues: list[FilingIssue]) -> None:
    typer.echo("\n⚠️  Issues:")
    for i in issues:
        age = ""
        if i.updated_at:
            from datetime import datetime, timezone

            delta = datetime.now(timezone.utc) - i.updated_at
            age = f" ({delta.days}d ago)" if delta.days > 0 else f" ({delta.seconds // 3600}h ago)"

        line = f"  - {i.ticker} {i.filing_type} ({i.accession_number}): {i.status}{age}"
        if i.error_message:
            line += f"\n    → {i.error_message}"
        typer.echo(line)


def _print_incomplete(rows: list[IncompleteFiling]) -> None:
    typer.echo("\n⚠️  Embedded but missing or near-empty sections (check the parse):")
    for r in rows:
        typer.echo(
            f"  - {r.ticker} {r.filing_type} {r.filed_date} "
            f"({r.accession_number}): {', '.join(r.missing)}"
        )


def _print_per_filing(rows: list[FilingDetail]) -> None:
    typer.echo("\nPer-filing breakdown:\n")
    header = (
        f"{'ticker':<8} {'accession':<24} {'type':<6} {'filed':<12} "
        f"{'status':<11} {'chunks':>7} {'emb':>5}"
    )
    typer.echo(header)
    typer.echo("─" * len(header))

    for r in rows:
        emb_pct = ""
        if r.chunks:
            pct = 100 * r.embedded / r.chunks
            emb_pct = f"{pct:.0f}%"
        typer.echo(
            f"{r.ticker:<8} "
            f"{r.accession_number:<24} "
            f"{r.filing_type:<6} "
            f"{str(r.filed_date):<12} "
            f"{r.status:<11} "
            f"{r.chunks:>7,} "
            f"{emb_pct:>5}"
        )


def _ingestion_service(edgar: EdgarClient, user_agent: str, cache_root: Path) -> IngestionService:
    return IngestionService(
        edgar_client=edgar,
        ticker_resolver=TickerResolver(user_agent, cache_root / "company_tickers.json"),
        embedding_service=EmbeddingService(),
        security_repo=ListedSecurityRepository(),
        filing_repo=FilingRepository(),
        document_repo=DocumentRepository(),
        section_repo=SectionRepository(),
        chunk_repo=ChunkRepository(),
    )


async def _reparse(accessions: list[str]) -> None:
    user_agent = require_env("EDGAR_USER_AGENT")
    cache_root = Path(os.environ.get("EDGAR_CACHE_DIR", "./data/edgar-cache"))

    skipped: list[str] = []
    await init_pool()
    try:
        async with EdgarClient(user_agent, cache_root / "filings") as edgar:
            service = _ingestion_service(edgar, user_agent, cache_root)
            for accession in accessions:
                try:
                    await service.reparse_filing(accession)
                except ValueError as e:
                    skipped.append(str(e))
                    continue
                typer.echo(f"Reparsed {accession}")
    finally:
        await close_pool()

    if skipped:
        typer.echo(f"Skipped {len(skipped)}:", err=True)
        for reason in skipped:
            typer.echo(f"  {reason}", err=True)
        raise typer.Exit(1)


async def _ingest(
    ticker: str,
    form_type: str,
    limit: int,
    since_year: int | None,
    retry_failed: bool = False,
) -> None:
    user_agent = require_env("EDGAR_USER_AGENT")
    cache_root = Path(os.environ.get("EDGAR_CACHE_DIR", "./data/edgar-cache"))

    await init_pool()
    try:
        async with EdgarClient(user_agent, cache_root / "filings") as edgar:
            service = _ingestion_service(edgar, user_agent, cache_root)
            since = date(since_year, 1, 1) if since_year else None
            await service.ingest_security(
                ticker=ticker,
                form_types=[form_type],
                limit=limit,
                since=since,
                retry_failed=retry_failed,
            )
    finally:
        await close_pool()


if __name__ == "__main__":
    app()
