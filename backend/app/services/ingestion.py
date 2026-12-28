"""Document parsing, recursive chunking, deduplication, and embedding."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import hashlib
import io
import re
import uuid
from pathlib import Path
from typing import Any

from langchain_text_splitters import RecursiveCharacterTextSplitter
from pypdf import PdfReader
from sqlalchemy.ext.asyncio import AsyncSession

from app.security.scanner import DefaultSecurityScanner
from app.services.embedding import embedding_service
from app.services.vector_store import (
    find_existing_chunks,
    release_stale_chunks,
    update_chunk_flags,
    upsert_chunks,
)


_chunk_scanner = DefaultSecurityScanner()


def flag_poisoned_chunks(rows: list[dict[str, Any]]) -> int:
    """Scan chunks for hidden instructions (indirect prompt injection).

    Sets row["is_poisoned"] and records which rules fired in the chunk metadata,
    so the orchestrator quarantines the chunk at query time. Returns the count.
    """
    poisoned = 0
    for row in rows:
        result = _chunk_scanner.scan_chunk(row["text"])
        row["is_poisoned"] = result.is_poisoned
        if result.is_poisoned:
            row["metadata_json"]["security_flags"] = list(result.rules)
            poisoned += 1
    return poisoned


@dataclass(frozen=True)
class ParsedPage:
    text: str
    page_number: int
    section_header: str | None = None


def _parse_file(filename: str, content: bytes) -> list[ParsedPage]:
    suffix = Path(filename).suffix.lower()
    if suffix == ".pdf":
        reader = PdfReader(io.BytesIO(content))
        pages = [ParsedPage(page.extract_text() or "", index + 1) for index, page in enumerate(reader.pages)]
    elif suffix in {".txt", ".md"}:
        text = content.decode("utf-8-sig")
        if suffix == ".md":
            section = ""
            current: list[str] = []
            pages = []
            for line in text.splitlines():
                heading = re.match(r"^\s{0,3}#{1,6}\s+(.+?)\s*#*\s*$", line)
                if heading and current:
                    pages.append(ParsedPage("\n".join(current).strip(), 1, section or None))
                    current = []
                if heading:
                    section = heading.group(1).strip()
                current.append(line)
            if current:
                pages.append(ParsedPage("\n".join(current).strip(), 1, section or None))
        else:
            pages = [ParsedPage(text, 1)]
    else:
        raise ValueError("Supported document types are PDF, TXT, and Markdown")
    if not any(page.text.strip() for page in pages):
        raise ValueError("The document contains no extractable text")
    return pages


def _hash(value: str) -> str:
    normalized = " ".join(value.casefold().split())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def _split_pages(
    pages: list[ParsedPage],
    filename: str,
    chunk_size: int,
    chunk_overlap: int,
    document_id: str | None = None,
) -> list[dict[str, Any]]:
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        length_function=len,
        separators=["\n\n", "\n", ". ", " ", ""],
        add_start_index=True,
    )
    output = []
    position = 0
    for page in pages:
        if not page.text.strip():
            continue
        for item in splitter.create_documents([page.text]):
            body = item.page_content.strip()
            if not body:
                continue
            chunk_id = uuid.uuid4()
            content_hash = _hash(body)
            # Keyed by content, not position: inserting text near the top of a new
            # version must not overwrite a chunk that is still in the document.
            source_material = f"{filename.casefold()}|{content_hash}"
            chunk_metadata = {
                "chunk_id": str(chunk_id),
                "source_filename": filename,
                "page_number": page.page_number,
                "section_header": page.section_header,
                "position": position,
                "start_index": item.metadata.get("start_index", 0),
            }
            if document_id is not None:
                chunk_metadata["document_id"] = document_id
            output.append({
                "id": chunk_id,
                "text": body,
                "position": position,
                "content_hash": content_hash,
                "source_key": hashlib.sha256(source_material.encode()).hexdigest(),
                "metadata_json": chunk_metadata,
            })
            position += 1
    return output


async def ingest_document(
    db: AsyncSession,
    project_id: uuid.UUID,
    filename: str,
    content: bytes,
    *,
    chunk_size: int = 1200,
    chunk_overlap: int = 160,
) -> dict[str, Any]:
    """Parse and store a document, returning inserted, duplicate, and replaced counts."""
    try:
        pages = await asyncio.to_thread(_parse_file, filename, content)
    except (UnicodeDecodeError, ValueError):
        raise
    except Exception as exc:
        raise ValueError("The uploaded file could not be parsed") from exc
    document_id = str(uuid.uuid5(project_id, filename.casefold()))
    candidates = await asyncio.to_thread(
        _split_pages, pages, filename, chunk_size, chunk_overlap, document_id
    )
    # A repeated section is stored once; two identical rows would break the insert.
    unique: dict[str, dict[str, Any]] = {}
    for row in candidates:
        unique.setdefault(row["content_hash"], row)
    repeated_count = len(candidates) - len(unique)
    candidates = list(unique.values())
    prior = await find_existing_chunks(db, project_id, candidates)

    # Scan every chunk, duplicates too, so a stored flag follows the current rules.
    poisoned_count = flag_poisoned_chunks(candidates)

    to_embed: list[dict[str, Any]] = []
    flag_updates: dict[uuid.UUID, bool] = {}
    duplicate_count = repeated_count
    for row in candidates:
        same_content = prior.get(f"hash:{row['content_hash']}")
        if same_content:
            row["id"] = same_content.id
            existing_metadata = dict(same_content.metadata_json or row["metadata_json"])
            existing_metadata.setdefault("document_id", document_id)
            row["metadata_json"] = existing_metadata
            row["metadata_json"]["chunk_id"] = str(same_content.id)
            if bool(same_content.is_poisoned) != row["is_poisoned"]:
                flag_updates[same_content.id] = row["is_poisoned"]
            duplicate_count += 1
            continue
        row["metadata_json"]["document_refs"] = {document_id: filename}
        row["document_name"] = filename
        to_embed.append(row)

    if to_embed:
        vectors = await asyncio.to_thread(embedding_service.embed_documents, [row["text"] for row in to_embed])
        for row, vector in zip(to_embed, vectors, strict=True):
            if len(vector) != 768:
                raise RuntimeError(f"Embedding model returned {len(vector)} dimensions; expected 768")
            row["project_id"] = project_id
            row["embedding"] = vector
    # Embedding succeeded, so it is safe to drop what the old version no longer has.
    # Runs in the same transaction as the insert below.
    removed_count = await release_stale_chunks(
        db, project_id, document_id, filename, {row["content_hash"] for row in candidates}
    )
    if to_embed:
        await upsert_chunks(db, to_embed)
    else:
        await db.commit()
    if flag_updates:
        await update_chunk_flags(db, flag_updates)

    return {
        "total_chunks": len(candidates),
        "inserted_chunks": len(to_embed),
        "replaced_chunks": removed_count,
        "duplicate_chunks": duplicate_count,
        "poisoned_chunks": poisoned_count,
        "flagged_chunks": sum(1 for row in candidates if row["is_poisoned"]),
        "chunks": [
            {**row["metadata_json"], "text": row["text"], "is_poisoned": row["is_poisoned"]}
            for row in candidates
        ],
    }
