"""Canonical immutable origin metadata in the host application."""

import json
from collections.abc import Iterable
from hashlib import sha256
from uuid import UUID

from pydantic import JsonValue, ValidationError
from sqlalchemy import any_, insert, literal, select
from sqlalchemy.ext.asyncio import AsyncConnection

from rag_access_guard_api.persistence.origins import DocumentOriginRecord
from rag_access_guard_api.schemas.origin import DocumentOrigin


class InvalidOriginError(Exception):
    """Corrupt publisher metadata fails closed without exposing stored fields."""


def canonical_origin_hash(origin: DocumentOrigin) -> str:
    """Compute the version's canonical metadata identity."""
    return sha256(
        json.dumps(
            origin.model_dump(mode="json"),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()


async def store_origin(
    connection: AsyncConnection, version_id: UUID, origin: DocumentOrigin
) -> None:
    """Participate in the new version's transaction; the database enforces append-only timing."""
    _ = await connection.execute(
        insert(DocumentOriginRecord).values(
            version_id=version_id,
            origin=origin.model_dump(mode="json"),
            origin_sha256=canonical_origin_hash(origin),
        )
    )


class TransactionOrigins:
    """Batch immutable publisher metadata for versions authorized in a single transaction."""

    def __init__(self, connection: AsyncConnection) -> None:
        """Bind the projection to the current read, never to the connection pool."""
        self._connection: AsyncConnection = connection
        self._values: dict[UUID, DocumentOrigin | None] = {}
        self._invalid: set[UUID] = set()

    async def load(self, version_ids: Iterable[UUID]) -> None:
        """Validate each row independently. Only a missing legacy row has no publisher."""
        pending = set(version_ids).difference(self._values, self._invalid)
        if not pending:
            return
        rows = (
            await self._connection.execute(
                select(
                    DocumentOriginRecord.version_id,
                    DocumentOriginRecord.origin,
                    DocumentOriginRecord.origin_sha256,
                ).where(DocumentOriginRecord.version_id == any_(literal(list(pending))))
            )
        ).tuples()
        for version_id, metadata, digest in rows:
            pending.remove(version_id)
            try:
                self._values[version_id] = verified_origin(metadata, digest)
            except InvalidOriginError:
                self._invalid.add(version_id)
        self._values.update(dict.fromkeys(pending))

    def get(self, version_id: UUID) -> DocumentOrigin | None:
        """Reject corrupt or unrequested versions rather than treating them as legacy rows."""
        if version_id not in self._values or not self._connection.in_transaction():
            raise InvalidOriginError
        return self._values[version_id]


async def read_version_origin(
    connection: AsyncConnection, version_id: UUID
) -> DocumentOrigin | None:
    """Read one version after a content or administrative metadata check."""
    origins = TransactionOrigins(connection)
    await origins.load((version_id,))
    return origins.get(version_id)


def verified_origin(metadata: dict[str, JsonValue] | None, digest: str | None) -> DocumentOrigin:
    """Verify a stored origin digest before projecting its publisher metadata."""
    try:
        origin = DocumentOrigin.model_validate(metadata)
    except ValidationError:
        raise InvalidOriginError from None
    if canonical_origin_hash(origin) != digest:
        raise InvalidOriginError
    return origin
