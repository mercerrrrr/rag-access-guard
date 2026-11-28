from rag_access_guard_api.schemas.chat import ThreadDetail
from tests.integration.policy_probe import capture_sql
from tests.support.stored_chat import StoredChatCase


def test_thread_batches_witness_and_body_reads_after_authorization(
    stored_chat_case: StoredChatCase,
) -> None:
    with capture_sql() as statements:
        response = stored_chat_case.read()
    assert response.status_code == 200
    detail = ThreadDetail.model_validate_json(response.content)
    assert detail.turns == tuple(answer.turn for answer in stored_chat_case.answers)

    source_queries = [sql for sql in statements if "FROM turn_sources" in sql]
    body_queries = [sql for sql in statements if "chat_turns.answer" in sql]
    title_queries = [sql for sql in statements if "documents.title" in sql]
    assert len(source_queries) == 1
    assert len(body_queries) == 1
    assert len(title_queries) == 1
    last_policy_check = max(i for i, sql in enumerate(statements) if "FROM document_chunks" in sql)
    assert statements.index(body_queries[0]) > last_policy_check
    assert statements.index(title_queries[0]) > last_policy_check
