"""NLWeb Schema.org Mapper: JSON-LD normalizer, BM25 ranker, and NLWeb MCP citation emitter."""
from .core import (
    SUPPORTED_SCHEMA_TYPES,
    NormalizedSchemaEntity,
    SchemaMapperError,
    SchemaOrgCatalogIndex,
    SchemaSearchResult,
    normalize_jsonld_entities,
)

__version__ = "0.1.0"
__all__ = [
    "SUPPORTED_SCHEMA_TYPES",
    "NormalizedSchemaEntity",
    "SchemaMapperError",
    "SchemaOrgCatalogIndex",
    "SchemaSearchResult",
    "normalize_jsonld_entities",
]
