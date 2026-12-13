import logging
from datetime import date
from pathlib import Path

from app.edgar_research.domain.chunk import Chunk, chunk_from_draft
from app.edgar_research.domain.document import Document
from app.edgar_research.domain.filing import Filing
from app.edgar_research.domain.listed_security import ListedSecurity
from app.edgar_research.domain.section import Section
from app.edgar_research.domain.values import FilingStatus
from app.edgar_research.infrastructure.chunking.section_chunker import chunk_filing
from app.edgar_research.infrastructure.edgar.client import (
    ANNUAL_FORMS,
    ANNUAL_REPORTS_NEEDED,
    EdgarClient,
    periodic_forms,
)
from app.edgar_research.infrastructure.edgar.models import FilingSummary
from app.edgar_research.infrastructure.edgar.ticker_resolver import TickerResolver
from app.edgar_research.infrastructure.parsing.filing_parser import parse_filing
from app.edgar_research.infrastructure.repositories.chunk_repo import ChunkRepository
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

from .embedding_service import EmbeddingService

logger = logging.getLogger(__name__)


class IngestionService:
    """
    Orchestrates the full ingestion pipeline for one ListedSecurity.

    Each phase is idempotent and corresponds to a FilingStatus transition.
    Re-running ingestion picks up from wherever the last run left off.
    """

    def __init__(
        self,
        edgar_client: EdgarClient,
        ticker_resolver: TickerResolver,
        embedding_service: EmbeddingService,
        security_repo: ListedSecurityRepository,
        filing_repo: FilingRepository,
        document_repo: DocumentRepository,
        section_repo: SectionRepository,
        chunk_repo: ChunkRepository,
    ):
        self.edgar = edgar_client
        self.resolver = ticker_resolver
        self.embedder = embedding_service
        self.security_repo = security_repo
        self.filing_repo = filing_repo
        self.document_repo = document_repo
        self.section_repo = section_repo
        self.chunk_repo = chunk_repo

    # ----------------------- Top-level entry point -----------------------
    async def ingest_security(
        self,
        ticker: str,
        form_types: list[str] | None = None,
        limit: int | None = None,
        since: date | None = None,
        retry_failed: bool = False,
        filed_before: date | None = None,
    ) -> None:
        """
        Pull recent filings for a ticker and run them through the full pipeline.

        `filed_before` makes "recent" mean recent as of that date: a run dated
        in the past asking for the latest 10-Q gets the one it could have
        read, not today's, which its own retrieval bound would then hide.

        Idempotent: known filings are re-checked but not re-downloaded if
        already in their target state.

        A filing marked FAILED is skipped unless `retry_failed`, in which
        case it goes back to DISCOVERED through the domain state machine and
        walks the pipeline again. Every step skips work already done, so a
        retry repeats only what failed. FAILED used to be terminal: nothing
        reset it, so one transient error (an embeddings 429, a timeout)
        removed a filing from the index until someone edited the database.
        """
        security = await self._upsert_security(ticker)
        assert security.id is not None
        logger.info("Resolved %s -> security id=%s cik=%s", ticker, security.id, security.cik)

        if form_types is None:
            family = await self.edgar.default_form_types(security.cik)
            logger.info("No form_types given for %s — detected %s", ticker, family)
            summaries = _latest_annuals_first(
                _filed_by(
                    await self.edgar.list_filings(
                        cik=security.cik, form_types=periodic_forms(family), since=since
                    ),
                    filed_before,
                ),
                limit,
            )
        else:
            summaries = _filed_by(
                await self.edgar.list_filings(cik=security.cik, form_types=form_types, since=since),
                filed_before,
            )
            if limit:
                summaries = summaries[:limit]
        logger.info("Found %d filings to consider", len(summaries))

        # Phase 1: Discover (upsert filing rows, no work done yet)
        filings = []
        for summary in summaries:
            filing = await self._upsert_filing(security.id, summary)
            filings.append((filing, summary))

        # Phase 2: Walk each filing forward through states
        for filing, summary in filings:
            assert filing.id is not None
            if filing.status == FilingStatus.FAILED:
                if not retry_failed:
                    logger.warning(
                        "Filing %s is FAILED (%s) and was skipped — rerun with "
                        "retry_failed to try it again",
                        filing.accession_number,
                        filing.error_message,
                    )
                    continue
                logger.info(
                    "Retrying FAILED filing %s (was: %s)",
                    filing.accession_number,
                    filing.error_message,
                )
                filing.transition_to(FilingStatus.DISCOVERED)
                await self.filing_repo.mark_status(filing.id, FilingStatus.DISCOVERED)
            try:
                await self._advance_filing(filing, summary, security)
            except Exception as e:
                logger.exception("Filing %s failed", filing.accession_number)
                await self.filing_repo.mark_status(filing.id, FilingStatus.FAILED, str(e))

    # ----------------------- Discovery -----------------------

    async def _upsert_security(self, ticker: str) -> ListedSecurity:
        cik = await self.resolver.resolve(ticker)
        if not cik:
            raise ValueError(f"Unknown ticker: {ticker}")

        name = await self.resolver.company_name(ticker) or ticker
        existing = await self.security_repo.get_by_cik(cik)
        if existing and existing.name != existing.ticker:
            return existing
        # New, or stored before names were looked up (when name was the ticker).
        security = existing or ListedSecurity(cik=cik, ticker=ticker, name=name)
        return await self.security_repo.upsert(security.model_copy(update={"name": name}))

    async def _upsert_filing(self, security_id: int, summary: FilingSummary) -> Filing:
        existing = await self.filing_repo.get_by_accession(summary.accession_number)
        if existing:
            return existing

        filing = Filing(
            security_id=security_id,
            filing_type=summary.form,
            filed_date=summary.filing_date,
            period_of_report=summary.report_date,
            accession_number=summary.accession_number,
            status=FilingStatus.DISCOVERED,
        )
        return await self.filing_repo.upsert(filing)

    async def reparse_filing(self, accession_number: str) -> None:
        """Rebuild one filing's sections, chunks and embeddings from its
        downloaded document, with no call to SEC.

        Parsing skips a document that already has sections, so a parser fix
        never reached filings ingested before it, and `ingest` can't resume
        a filing reset by hand because it only walks SEC's live filing list.
        This deletes the sections (chunks cascade) and walks the filing
        forward from DOWNLOADED.
        """
        filing = await self.filing_repo.get_by_accession(accession_number)
        if filing is None:
            raise ValueError(f"No filing {accession_number} in the corpus")
        assert filing.id is not None
        documents = await self.document_repo.list_for_filing(filing.id)
        if not documents:
            raise ValueError(
                f"Filing {accession_number} has no downloaded document — run ingest instead"
            )

        for doc in documents:
            assert doc.id is not None
            deleted = await self.section_repo.delete_for_document(doc.id)
            logger.info("Filing %s: deleted %d sections", accession_number, deleted)

        if filing.status == FilingStatus.FAILED:
            filing.transition_to(FilingStatus.DISCOVERED)
        filing.transition_to(FilingStatus.DOWNLOADED)
        await self.filing_repo.mark_status(filing.id, FilingStatus.DOWNLOADED)

        security = await self.security_repo.get_by_id(filing.security_id)
        await self._advance_filing(filing, None, security)

    # ----------------------- State transitions -----------------------

    async def _advance_filing(
        self,
        filing: Filing,
        summary: FilingSummary | None,
        security: ListedSecurity,
    ) -> None:
        """Walk one filing through whatever transitions remain."""
        # Re-load to catch up to current state in DB
        current = await self.filing_repo.get_by_accession(filing.accession_number)
        assert current and current.id is not None

        if current.status == FilingStatus.DISCOVERED:
            assert summary is not None, "reparse passes no summary but starts at DOWNLOADED"
            await self._download(current, summary, security)
            current.status = FilingStatus.DOWNLOADED

        if current.status == FilingStatus.DOWNLOADED:
            await self._parse(current, security)
            current.status = FilingStatus.PARSED

        if current.status == FilingStatus.PARSED:
            await self._chunk(current, security)
            current.status = FilingStatus.CHUNKED

        if current.status == FilingStatus.CHUNKED:
            await self._embed(current)
            current.status = FilingStatus.EMBEDDED

        logger.info(
            "Filing %s: final status %s",
            current.accession_number,
            current.status.value,
        )

    async def _download(
        self,
        filing: Filing,
        summary: FilingSummary,
        security: ListedSecurity,
    ) -> None:
        """Fetch the primary document, register Document row."""
        assert filing.id is not None
        # If a document already exists for this filing, skip the fetch
        existing_docs = await self.document_repo.list_for_filing(filing.id)
        if existing_docs:
            await self.filing_repo.mark_status(filing.id, FilingStatus.DOWNLOADED)
            return

        local_path = await self.edgar.download_filing(security.cik, summary)
        original_url = self.edgar.ARCHIVES_URL.format(
            cik=str(int(security.cik)),
            accession=summary.accession_no_dashes,
            document=summary.primary_document,
        )

        document = Document(
            filing_id=filing.id,
            primary_document_name=summary.primary_document,
            document_type=summary.form,
            original_url=original_url,
            local_path=str(local_path),
        )
        await self.document_repo.insert(document)
        await self.filing_repo.mark_status(filing.id, FilingStatus.DOWNLOADED)
        logger.info("Downloaded filing %s", filing.accession_number)

    async def _parse(self, filing: Filing, security: ListedSecurity) -> None:
        """Parse HTML into Section rows."""
        assert filing.id is not None
        documents = await self.document_repo.list_for_filing(filing.id)
        if not documents:
            raise RuntimeError(f"Filing {filing.accession_number} has no Document row to parse")

        # If sections already exist for any doc, skip
        for doc in documents:
            assert doc.id is not None
            existing = await self.section_repo.list_for_document(doc.id)
            if existing:
                continue

            parsed_sections = parse_filing(Path(doc.local_path), form_type=doc.document_type)
            section_models = [
                Section(
                    document_id=doc.id,
                    section_path=ps.section_path,
                    order=ps.order,
                    content=ps.content,
                )
                for ps in parsed_sections
            ]
            await self.section_repo.bulk_insert(section_models)

        await self.filing_repo.mark_status(filing.id, FilingStatus.PARSED)
        logger.info("Parsed filing %s", filing.accession_number)

    async def _chunk(self, filing: Filing, security: ListedSecurity) -> None:
        """Produce chunks for every section of the filing."""
        assert filing.id is not None
        documents = await self.document_repo.list_for_filing(filing.id)
        for doc in documents:
            assert doc.id is not None
            sections = await self.section_repo.list_for_document(doc.id)
            if not sections:
                continue

            # Convert persisted sections back into parser-shaped objects
            # for the chunker, since chunk_filing operates on ParsedSection
            from app.edgar_research.infrastructure.parsing.models import ParsedSection

            parsed = [
                ParsedSection(
                    section_path=s.section_path,
                    order=s.order,
                    content=s.content,
                )
                for s in sections
            ]
            drafts = chunk_filing(parsed)
            # Replace, never append: see ChunkRepository.delete_for_sections.
            section_ids = []
            for s in sections:
                assert s.id is not None
                section_ids.append(s.id)
            cleared = await self.chunk_repo.delete_for_sections(section_ids)
            if cleared:
                logger.warning(
                    "Filing %s: cleared %d chunks left by an interrupted run before re-chunking",
                    filing.accession_number,
                    cleared,
                )

            # Map drafts back to their section_id by (section_path, order).
            # Each draft inherits from the section at the index matching
            # its global chunk_index — but actually we need to match by
            # section_path since drafts don't carry order. Easier to lift
            # the chunker output per section.
            chunks_to_save: list[Chunk] = []
            section_by_path = {tuple(s.section_path): s for s in sections}
            for draft in drafts:
                key = tuple(draft.section_path)
                section = section_by_path.get(key)
                if section is None:
                    logger.warning("No section matched chunk path %s", draft.section_path)
                    continue
                assert section.id is not None
                chunks_to_save.append(
                    chunk_from_draft(
                        draft=draft,
                        section_id=section.id,
                        ticker=security.ticker,
                        filed_date=filing.filed_date,
                        filing_type=filing.filing_type,
                    )
                )

            await self.chunk_repo.bulk_insert(chunks_to_save)

        await self.filing_repo.mark_status(filing.id, FilingStatus.CHUNKED)
        logger.info("Chunked filing %s", filing.accession_number)

    async def _embed(self, filing: Filing) -> None:
        """Embed chunks that don't yet have vectors."""
        assert filing.id is not None
        chunks = await self.chunk_repo.list_without_embeddings(filing_id=filing.id)
        if not chunks:
            await self.filing_repo.mark_status(filing.id, FilingStatus.EMBEDDED)
            return

        logger.info("Embedding %d chunks for filing %s", len(chunks), filing.accession_number)
        security = await self.security_repo.get_by_id(filing.security_id)
        vectors = await self.embedder.embed_many([c.embedding_text(security.name) for c in chunks])
        updates = []
        for c, v in zip(chunks, vectors):
            assert c.id is not None
            updates.append((c.id, v))
        await self.chunk_repo.update_embeddings(updates)
        await self.filing_repo.mark_status(filing.id, FilingStatus.EMBEDDED)
        logger.info("Embedded filing %s", filing.accession_number)


def _filed_by(summaries: list[FilingSummary], filed_before: date | None) -> list[FilingSummary]:
    """The filings filed on or before `filed_before`, all of them when None."""
    if filed_before is None:
        return summaries
    return [s for s in summaries if s.filing_date <= filed_before]


def _latest_annuals_first(summaries: list[FilingSummary], limit: int | None) -> list[FilingSummary]:
    """The latest annual reports, then the newest other periodic reports up
    to `limit`. Newest-first alone gave AVGO and ACN three 10-Qs and no 10-K."""
    annuals = [s for s in summaries if s.form in ANNUAL_FORMS][:ANNUAL_REPORTS_NEEDED]
    picked = annuals + [s for s in summaries if s not in annuals]
    return picked[:limit] if limit else picked
