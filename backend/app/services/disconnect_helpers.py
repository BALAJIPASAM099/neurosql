from app.services.db_connector import disconnect_database
from app.services.schema_rag import drop_schema_index


def drop_cached(connection_id: int):
    """Forget the pooled engine and schema index for a connection."""
    disconnect_database(connection_id)
    drop_schema_index(connection_id)
