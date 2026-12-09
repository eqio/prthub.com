from django.contrib.postgres.operations import TrigramExtension
from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("search", "0001_initial"), ("clipboard", "0001_initial")]

    operations = [
        TrigramExtension(),
        migrations.RunSQL(
            [
                "CREATE INDEX search_doc_title_trgm ON search_searchdoc USING gin (title_norm gin_trgm_ops)",
                "CREATE INDEX search_doc_text_trgm ON search_searchdoc USING gin (text_norm gin_trgm_ops)",
                "CREATE INDEX search_doc_terms_trgm ON search_searchdoc USING gin (terms_norm gin_trgm_ops)",
                "CREATE INDEX search_doc_identifiers ON search_searchdoc USING gin (identifiers)",
                "CREATE INDEX search_doc_ngrams ON search_searchdoc USING gin (ngrams)",
                "CREATE INDEX search_doc_categories ON search_searchdoc USING gin (category_ids)",
                "CREATE INDEX search_doc_tags ON search_searchdoc USING gin (tag_ids)",
                "CREATE INDEX clip_body_trgm ON clipboard_clipentry USING gin (lower(body) gin_trgm_ops)",
                "CREATE INDEX clip_title_trgm ON clipboard_clipentry USING gin (lower(title) gin_trgm_ops)",
            ],
            [
                "DROP INDEX IF EXISTS search_doc_title_trgm", "DROP INDEX IF EXISTS search_doc_text_trgm",
                "DROP INDEX IF EXISTS search_doc_terms_trgm", "DROP INDEX IF EXISTS search_doc_identifiers",
                "DROP INDEX IF EXISTS search_doc_ngrams", "DROP INDEX IF EXISTS search_doc_categories",
                "DROP INDEX IF EXISTS search_doc_tags", "DROP INDEX IF EXISTS clip_body_trgm",
                "DROP INDEX IF EXISTS clip_title_trgm",
            ],
        ),
    ]
