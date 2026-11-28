"""Reauthorize each stored answer before loading any protected response fields."""

from collections import defaultdict
from collections.abc import Iterable
from typing import assert_never
from uuid import UUID

from sqlalchemy import Nullable, any_, literal, select

from rag_access_guard import Guard, SourceRef
from rag_access_guard_api.adapters.llm import FakeTokenCounter
from rag_access_guard_api.adapters.policy import PostgresPolicyReader
from rag_access_guard_api.persistence import ChatTurn, Document, DocumentVersion, TurnSource
from rag_access_guard_api.persistence.origins import DocumentOriginRecord
from rag_access_guard_api.schemas.chat import (
    AvailableTurn,
    PendingTurn,
    SourceView,
    ThreadDetail,
    TurnView,
    UnavailableTurn,
)
from rag_access_guard_api.services.chat_repository import get_owned_thread
from rag_access_guard_api.services.chat_state import StoredTurn, neutral_view
from rag_access_guard_api.services.chat_turns import load_turns
from rag_access_guard_api.services.origin import verified_origin
from rag_access_guard_api.services.security import ReadUoW, database_clock, revalidate_session
from rag_access_guard_api.services.source_closure import closure_matches
from rag_access_guard_api.services.sources import build_source_url


async def read_thread(uow: ReadUoW, thread_id: UUID, *, session_token: str) -> ThreadDetail:
    """Project the entire owned thread under its current policy lock."""
    thread = await get_owned_thread(uow, thread_id, lock=True)
    await revalidate_session(uow, session_token)
    turns = await load_turns(uow, thread_id)
    return ThreadDetail(
        id=thread.id,
        title=thread.title,
        revision=thread.revision,
        created_at=thread.created_at,
        turns=await _project_turns(uow, turns),
    )


async def read_turn(uow: ReadUoW, turn: StoredTurn) -> TurnView:
    """Use the same projection for a completed, owner-checked request replay."""
    return (await _project_turns(uow, (turn,)))[0]


async def _project_turns(uow: ReadUoW, turns: tuple[StoredTurn, ...]) -> tuple[TurnView, ...]:
    answers = await _read_answers(
        uow, tuple(t for t in turns if t.state == "available" and t.provenance_complete)
    )
    views: list[TurnView] = []
    for turn in turns:
        match turn.state:
            case "available":
                view = answers.get(turn.id)
                views.append(
                    view
                    if view is not None
                    else UnavailableTurn(
                        id=turn.id, request_id=turn.request_id, user_input=turn.user_input
                    )
                )
            case "neutral":
                views.append(neutral_view(turn, turn.neutral_reason or "interrupted"))
            case "pending":
                now = await database_clock(uow.connection)
                if turn.lease_expires_at is None or now >= turn.lease_expires_at:
                    views.append(neutral_view(turn, "interrupted"))
                else:
                    views.append(
                        PendingTurn(
                            id=turn.id, request_id=turn.request_id, user_input=turn.user_input
                        )
                    )
            case _:
                assert_never(turn.state)
    return tuple(views)


async def _turn_sources(uow: ReadUoW, turns: tuple[StoredTurn, ...]) -> dict[UUID, list[SourceRef]]:
    rows = (
        await uow.connection.execute(
            select(
                TurnSource.turn_id,
                TurnSource.document_id,
                TurnSource.document_version_id,
                TurnSource.chunk_id,
            )
            .where(TurnSource.turn_id == any_(literal([t.id for t in turns])))
            .order_by(
                TurnSource.turn_id,
                TurnSource.position.asc().nulls_last(),
                TurnSource.document_id,
                TurnSource.document_version_id,
                TurnSource.chunk_id,
            )
        )
    ).tuples()
    refs: defaultdict[UUID, list[SourceRef]] = defaultdict(list)
    for turn_id, doc, version, chunk in rows:
        refs[turn_id].append(
            SourceRef(document_id=doc, document_version_id=version, chunk_id=chunk)
        )
    return refs


async def _read_answers(uow: ReadUoW, turns: tuple[StoredTurn, ...]) -> dict[UUID, AvailableTurn]:
    """Authorize complete witnesses for each answer before fetching any body or title."""
    if not turns:
        return {}
    by_turn = await _turn_sources(uow, turns)
    allowed: dict[UUID, tuple[SourceRef, ...]] = {}
    reader = PostgresPolicyReader(uow)
    guard = Guard(FakeTokenCounter())
    for turn in turns:
        refs = tuple(by_turn.get(turn.id, ()))
        if not closure_matches(refs, turn.source_closure_sha256):
            continue
        decision = await guard.authorize_read(uow.principal.principal_id, refs, reader)
        if decision.reason == "policy_unavailable":
            return {}
        if decision.allowed:
            allowed[turn.id] = refs
    if not allowed:
        return {}
    bodies = dict(
        (
            await uow.connection.execute(
                select(ChatTurn.id, ChatTurn.answer).where(
                    ChatTurn.id == any_(literal(list(allowed)))
                )
            )
        )
        .tuples()
        .all()
    )
    sources = await _source_views(uow, (ref for refs in allowed.values() for ref in refs))
    return {
        turn.id: AvailableTurn(
            id=turn.id,
            request_id=turn.request_id,
            user_input=turn.user_input,
            answer=body,
            sources=tuple(sources[ref] for ref in allowed[turn.id]),
        )
        for turn in turns
        if (body := bodies.get(turn.id)) is not None
        and all(ref in sources for ref in allowed[turn.id])
    }


async def _source_views(uow: ReadUoW, refs: Iterable[SourceRef]) -> dict[SourceRef, SourceView]:
    refs_by_version: defaultdict[UUID, set[SourceRef]] = defaultdict(set)
    for ref in refs:
        refs_by_version[ref.document_version_id].add(ref)
    rows = (
        await uow.connection.execute(
            select(
                DocumentVersion.id,
                Document.title,
                Nullable(DocumentOriginRecord.version_id),
                Nullable(DocumentOriginRecord.origin),
                Nullable(DocumentOriginRecord.origin_sha256),
            )
            .join(Document, Document.id == DocumentVersion.document_id)
            .outerjoin(DocumentOriginRecord, DocumentOriginRecord.version_id == DocumentVersion.id)
            .where(DocumentVersion.id == any_(literal(list(refs_by_version))))
        )
    ).tuples()
    sources: dict[SourceRef, SourceView] = {}
    for version, title, origin_id, metadata, digest in rows:
        origin = None if origin_id is None else verified_origin(metadata, digest)
        for ref in refs_by_version[version]:
            sources[ref] = SourceView(
                document_id=ref.document_id,
                document_version_id=version,
                chunk_id=ref.chunk_id,
                title=title,
                url=build_source_url(ref),
                origin=origin,
            )
    return sources
