"""Allow patched PDF extraction while preserving immutable historical recipes."""

from alembic import op

revision = "0016_pdf_parser_patch"
down_revision = "0015_assistant_help"
branch_labels = None
depends_on = None

CONSTRAINT = "ck_document_versions_parser_revision"
PARSER_CHECK = """(media_type IN ('text/plain','text/markdown') AND parser_revision='utf8-text-v1')
    OR (media_type='application/pdf' AND parser_revision IN ({pdf_revisions})
        AND octet_length(extracted_text)<=8388608
        AND substring(original_bytes from 1 for 5)=decode('255044462d','hex'))
    OR (media_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document'
        AND parser_revision='python-docx-body-v1:1.2.0'
        AND octet_length(extracted_text)<=8388608
        AND substring(original_bytes from 1 for 4)=decode('504b0304','hex'))"""


def _replace(pdf_revisions: str) -> None:
    op.drop_constraint(CONSTRAINT, "document_versions", type_="check")
    op.create_check_constraint(
        CONSTRAINT, "document_versions", PARSER_CHECK.format(pdf_revisions=pdf_revisions)
    )


def upgrade() -> None:
    """Accept both recorded recipes without reparsing content or changing grants."""
    _replace("'pypdf-plain-v1:6.19.0','pypdf-plain-v1:6.21.4'")


def downgrade() -> None:
    """Prevent reverting to a schema that cannot represent already indexed documents."""
    op.execute("LOCK TABLE document_versions IN ACCESS EXCLUSIVE MODE")
    op.execute("""DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM document_versions
                   WHERE parser_revision='pypdf-plain-v1:6.21.4') THEN
            RAISE EXCEPTION 'PDF downgrade requires compatible versions: patched parser in use';
        END IF;
    END $$""")
    _replace("'pypdf-plain-v1:6.19.0'")
