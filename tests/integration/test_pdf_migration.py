import json
from hashlib import sha256

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from rag_access_guard_api.persistence import DocumentChunk
from rag_access_guard_api.schemas.documents import DocumentSummary, DocumentVersionSummary
from rag_access_guard_api.schemas.ingestion import IngestionManifest
from rag_access_guard_api.services import ingestion
from tests.helpers.pdf_factory import legacy_pdf_extractor, text_pdf
from tests.support.chat import ChatHttp


def test_pdf_migration_preserves_text_and_refuses_pdf_data_loss(
    admin_client: TestClient,
    auth_database: Engine,
    registered_document: DocumentSummary,
) -> None:
    config = Config("apps/api/alembic.ini")
    with auth_database.connect() as connection:
        before = connection.execute(text("SELECT * FROM document_versions")).one()
    command.downgrade(config, "0007_chunk_embeddings")
    command.upgrade(config, "head")
    command.check(config)
    with auth_database.connect() as connection:
        assert connection.execute(text("SELECT * FROM document_versions")).one() == before
    response = admin_client.post(
        f"/api/admin/documents/{registered_document.id}/versions",
        files={"file": ("a.pdf", text_pdf(("source",)), "application/pdf")},
        headers={
            "Origin": "https://rag.test",
            "X-CSRF-Token": admin_client.cookies["__Host-rag_csrf"],
        },
    )
    assert response.status_code == 201
    with auth_database.connect() as connection:
        versions = connection.execute(text("SELECT * FROM document_versions ORDER BY id")).all()
    with pytest.raises(DBAPIError, match="PDF downgrade requires compatible versions"):
        command.downgrade(config, "0007_chunk_embeddings")
    with auth_database.connect() as connection:
        assert (
            connection.execute(text("SELECT * FROM document_versions ORDER BY id")).all()
            == versions
        )
        assert (
            connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            == "0016_pdf_parser_patch"
        )


def test_pdf_manifest_cannot_omit_parser_limits(
    admin_client: TestClient,
    auth_database: Engine,
) -> None:
    response = admin_client.post(
        "/api/admin/documents",
        data={"title": "PDF"},
        files={"file": ("a.pdf", text_pdf(("source",)), "application/pdf")},
        headers={
            "Origin": "https://rag.test",
            "X-CSRF-Token": admin_client.cookies["__Host-rag_csrf"],
        },
    )
    assert response.status_code == 201
    with auth_database.connect() as connection:
        manifest = IngestionManifest.model_validate(
            connection.execute(
                text("SELECT ingestion_manifest FROM document_versions")
            ).scalar_one()
        )
    incomplete = json.dumps(
        {
            "parser_revision": manifest.parser_revision,
            "chunker_revision": manifest.chunker_revision,
            "tokenizer_revision": manifest.tokenizer_revision,
            "embedding_model_id": manifest.embedding_model_id,
            "embedding_model_revision": manifest.embedding_model_revision,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    with (
        pytest.raises(IntegrityError, match="ck_document_versions_manifest"),
        auth_database.begin() as connection,
    ):
        _ = connection.execute(
            text("""INSERT INTO document_versions
            (id,document_id,original_bytes,content_sha256,extracted_text,text_sha256,
            media_type,byte_size,parser_revision,status,created_by,ingestion_manifest)
            SELECT gen_random_uuid(),document_id,original_bytes,content_sha256,
            extracted_text,text_sha256,media_type,byte_size,parser_revision,'stored',created_by,
            jsonb_set(ingestion_manifest,'{config_sha256}',to_jsonb(CAST(:hash AS text)))
            FROM document_versions"""),
            {"hash": sha256(incomplete.encode()).hexdigest()},
        )


@pytest.mark.usefixtures("self_grant")
def test_active_legacy_pdf_and_original_survive_parser_migration(
    admin_client: TestClient,
    auth_database: Engine,
    registered_document: DocumentSummary,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = Config("apps/api/alembic.ini")
    command.downgrade(config, "0015_assistant_help")
    raw = text_pdf(("Historical page",))

    with monkeypatch.context() as legacy:
        legacy.setattr(ingestion, "parse_pdf", legacy_pdf_extractor(raw, "Historical page"))
        response = admin_client.post(
            f"/api/admin/documents/{registered_document.id}/versions",
            files={"file": ("legacy.pdf", raw, "application/pdf")},
            headers=ChatHttp.csrf(admin_client),
        )
    assert response.status_code == 201
    version = DocumentVersionSummary.model_validate_json(response.content)
    saved_version = text("SELECT * FROM document_versions WHERE id = :version_id").bindparams(
        version_id=version.id
    )
    with auth_database.connect() as connection:
        before = connection.execute(saved_version).one()
        chunk_id = connection.execute(
            select(DocumentChunk.id).where(DocumentChunk.document_version_id == version.id)
        ).scalar_one()

    command.upgrade(config, "head")
    with auth_database.connect() as connection:
        assert connection.execute(saved_version).one() == before
    url = f"/api/documents/{registered_document.id}/versions/{version.id}"
    original = admin_client.get(f"{url}/original", params={"chunk_id": str(chunk_id)})
    assert original.status_code == 200
    assert original.content == raw
    source = admin_client.get(f"{url}/content", params={"chunk_id": str(chunk_id)})
    assert source.status_code == 200
    assert source.json()["text"] == "Historical page"
    command.downgrade(config, "0015_assistant_help")
    with pytest.raises(DBAPIError, match="PDF downgrade requires compatible versions"):
        command.downgrade(config, "0007_chunk_embeddings")
    with auth_database.connect() as connection:
        assert connection.execute(saved_version).one() == before
