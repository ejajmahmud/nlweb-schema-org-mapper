"""Core Schema.org JSON-LD normalizer, field-weighted BM25 index, and NLWeb MCP result emitter."""
import json
import math
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple


SUPPORTED_SCHEMA_TYPES: Set[str] = {"Product", "Recipe", "Article", "Event", "FAQPage"}
TOKEN_RE = re.compile(r"[a-z0-9]+")
STOPWORDS: Set[str] = {"a", "an", "and", "are", "for", "in", "is", "of", "on", "or", "the", "to", "with"}


class SchemaMapperError(ValueError):
    """Raised when Schema.org JSON-LD input or query parameters are invalid."""


@dataclass(frozen=True)
class NormalizedSchemaEntity:
    """Flattened, citation-ready representation of a Schema.org JSON-LD entity."""

    entity_id: str
    schema_type: str
    name: str
    description: str
    url: str
    keywords: Tuple[str, ...]
    body_text: str
    price: Optional[float] = None
    currency: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "entity_id": self.entity_id,
            "schema_type": self.schema_type,
            "name": self.name,
            "description": self.description,
            "url": self.url,
            "keywords": list(self.keywords),
            "price": self.price,
            "currency": self.currency,
            "metadata": self.metadata,
        }


@dataclass(frozen=True)
class SchemaSearchResult:
    """Ranked NLWeb search hit with BM25 score and citation payload."""

    entity: NormalizedSchemaEntity
    score: float
    grounding_snippet: str

    def to_nlweb_item(self) -> Dict[str, Any]:
        return {
            "@context": "https://schema.org",
            "@type": self.entity.schema_type,
            "name": self.entity.name,
            "url": self.entity.url,
            "score": round(self.score, 4),
            "grounding": self.grounding_snippet,
            "schema_object": self.entity.to_dict(),
        }


def _tokenize(text: str) -> List[str]:
    return [tok for tok in TOKEN_RE.findall(text.lower()) if tok not in STOPWORDS]


def _extract_type(raw_type: Any) -> str:
    if isinstance(raw_type, list) and raw_type:
        for item in raw_type:
            short = str(item).split("/")[-1]
            if short in SUPPORTED_SCHEMA_TYPES:
                return short
        return str(raw_type[0]).split("/")[-1]
    if isinstance(raw_type, str):
        return raw_type.split("/")[-1]
    return ""


def _parse_float(val: Any) -> Optional[float]:
    if val is None:
        return None
    try:
        return float(str(val).replace(",", "").strip())
    except ValueError:
        return None


def _resolve_node_ref(val: Any, id_map: Dict[str, Dict[str, Any]]) -> Any:
    if isinstance(val, dict) and "@id" in val and len(val) == 1:
        return id_map.get(str(val["@id"]), val)
    return val


def normalize_jsonld_entities(jsonld_docs: Any) -> List[NormalizedSchemaEntity]:
    """Normalize Schema.org JSON-LD documents (including @graph and @id refs) into entities."""
    docs = jsonld_docs if isinstance(jsonld_docs, list) else [jsonld_docs]
    raw_nodes: List[Dict[str, Any]] = []
    for doc in docs:
        if not isinstance(doc, dict):
            raise SchemaMapperError("JSON-LD document must be an object or list of objects")
        if "@graph" in doc and isinstance(doc["@graph"], list):
            raw_nodes.extend(n for n in doc["@graph"] if isinstance(n, dict))
        else:
            raw_nodes.append(doc)

    id_map: Dict[str, Dict[str, Any]] = {}
    for node in raw_nodes:
        nid = node.get("@id")
        if isinstance(nid, str) and nid:
            id_map[nid] = node

    entities: List[NormalizedSchemaEntity] = []
    for idx, node in enumerate(raw_nodes):
        stype = _extract_type(node.get("@type"))
        if stype not in SUPPORTED_SCHEMA_TYPES:
            continue

        name = str(node.get("name") or node.get("headline") or "").strip()
        desc = str(node.get("description") or "").strip()
        url = str(node.get("url") or node.get("@id") or f"urn:schema:{stype.lower()}:{idx}").strip()

        raw_kw = node.get("keywords", [])
        if isinstance(raw_kw, str):
            keywords = tuple(k.strip() for k in raw_kw.split(",") if k.strip())
        elif isinstance(raw_kw, list):
            keywords = tuple(str(k).strip() for k in raw_kw if str(k).strip())
        else:
            keywords = ()

        price: Optional[float] = None
        currency: Optional[str] = None
        meta: Dict[str, Any] = {}
        extra_parts: List[str] = []

        if stype == "Product":
            offers = node.get("offers")
            offer_obj = offers[0] if isinstance(offers, list) and offers else offers
            offer_obj = _resolve_node_ref(offer_obj, id_map)
            if isinstance(offer_obj, dict):
                price = _parse_float(offer_obj.get("price"))
                currency = str(offer_obj.get("priceCurrency") or "").upper() or None
                if offer_obj.get("availability"):
                    meta["availability"] = str(offer_obj["availability"]).split("/")[-1]
            brand = _resolve_node_ref(node.get("brand"), id_map)
            if isinstance(brand, dict) and brand.get("name"):
                meta["brand"] = str(brand["name"])
                extra_parts.append(meta["brand"])
            elif isinstance(brand, str):
                meta["brand"] = brand
                extra_parts.append(brand)

        elif stype == "Recipe":
            ingredients = node.get("recipeIngredient") or []
            if isinstance(ingredients, list):
                meta["ingredients_count"] = len(ingredients)
                extra_parts.extend(str(i) for i in ingredients)
            if node.get("prepTime"):
                meta["prepTime"] = str(node["prepTime"])

        elif stype == "Article":
            author = _resolve_node_ref(node.get("author"), id_map)
            if isinstance(author, dict) and author.get("name"):
                meta["author"] = str(author["name"])
                extra_parts.append(meta["author"])
            if node.get("datePublished"):
                meta["datePublished"] = str(node["datePublished"])
            if node.get("articleBody"):
                extra_parts.append(str(node["articleBody"]))

        elif stype == "Event":
            if node.get("startDate"):
                meta["startDate"] = str(node["startDate"])
            loc = _resolve_node_ref(node.get("location"), id_map)
            if isinstance(loc, dict) and loc.get("name"):
                meta["location"] = str(loc["name"])
                extra_parts.append(meta["location"])

        elif stype == "FAQPage":
            main_ent = node.get("mainEntity") or []
            qa_pairs = []
            for qitem in main_ent if isinstance(main_ent, list) else [main_ent]:
                qobj = _resolve_node_ref(qitem, id_map)
                if not isinstance(qobj, dict):
                    continue
                qtext = str(qobj.get("name") or "").strip()
                ans_obj = _resolve_node_ref(qobj.get("acceptedAnswer"), id_map)
                atext = str(ans_obj.get("text") or "").strip() if isinstance(ans_obj, dict) else ""
                if qtext:
                    qa_pairs.append({"question": qtext, "answer": atext})
                    extra_parts.append(f"{qtext} {atext}")
            if not name and qa_pairs:
                name = qa_pairs[0]["question"]
            meta["qa_count"] = len(qa_pairs)

        if not name:
            continue

        entities.append(
            NormalizedSchemaEntity(
                entity_id=str(node.get("@id") or f"{stype.lower()}-{idx}"),
                schema_type=stype,
                name=name,
                description=desc,
                url=url,
                keywords=keywords,
                body_text=" ".join(extra_parts).strip(),
                price=price,
                currency=currency,
                metadata=meta,
            )
        )

    return entities


class SchemaOrgCatalogIndex:
    """Field-weighted BM25 index over normalized Schema.org entities emitting NLWeb MCP results."""

    def __init__(self, entities: Sequence[NormalizedSchemaEntity], k1: float = 1.5, b: float = 0.75) -> None:
        self.entities: List[NormalizedSchemaEntity] = list(entities)
        self.k1 = k1
        self.b = b
        self._doc_tf: List[Counter] = []
        self._doc_len: List[float] = []
        self._df: Counter = Counter()

        for ent in self.entities:
            tf: Counter = Counter()
            for tok in _tokenize(ent.name):
                tf[tok] += 3.0
            for tok in _tokenize(" ".join(ent.keywords)):
                tf[tok] += 2.0
            for tok in _tokenize(ent.description):
                tf[tok] += 1.5
            for tok in _tokenize(ent.body_text):
                tf[tok] += 1.0
            self._doc_tf.append(tf)
            dlen = float(sum(tf.values()))
            self._doc_len.append(dlen)
            for term in tf.keys():
                self._df[term] += 1

        n_docs = len(self.entities)
        self._avgdl = (sum(self._doc_len) / n_docs) if n_docs else 1.0

    @classmethod
    def from_jsonld(cls, jsonld_docs: Any) -> "SchemaOrgCatalogIndex":
        """Build an index directly from raw Schema.org JSON-LD objects or arrays."""
        return cls(normalize_jsonld_entities(jsonld_docs))

    def search(
        self,
        query: str,
        schema_type: Optional[str] = None,
        max_price: Optional[float] = None,
        currency: Optional[str] = None,
        top_k: int = 5,
    ) -> List[SchemaSearchResult]:
        """Score natural-language intent queries using field-weighted BM25 and structured filters."""
        if not isinstance(query, str) or not query.strip():
            raise SchemaMapperError("Search query must be a non-empty string")
        if top_k <= 0:
            raise SchemaMapperError("top_k must be positive")
        if schema_type is not None and schema_type not in SUPPORTED_SCHEMA_TYPES:
            raise SchemaMapperError(f"Unsupported schema_type '{schema_type}'")

        q_tokens = _tokenize(query)
        if not q_tokens:
            q_tokens = [query.strip().lower()]

        n_docs = len(self.entities)
        results: List[SchemaSearchResult] = []
        norm_curr = currency.upper() if currency else None

        for idx, ent in enumerate(self.entities):
            if schema_type and ent.schema_type != schema_type:
                continue
            if max_price is not None:
                if ent.price is None or ent.price > max_price:
                    continue
            if norm_curr and ent.currency != norm_curr:
                continue

            tf_map = self._doc_tf[idx]
            dlen = self._doc_len[idx] or 1.0
            score = 0.0
            for tok in q_tokens:
                tf = tf_map.get(tok, 0.0)
                if tf <= 0.0:
                    continue
                df = self._df.get(tok, 0)
                idf = math.log(1.0 + (n_docs - df + 0.5) / (df + 0.5))
                denom = tf + self.k1 * (1.0 - self.b + self.b * (dlen / max(1.0, self._avgdl)))
                score += idf * ((tf * (self.k1 + 1.0)) / denom)

            if score > 0.0:
                price_txt = f" ({ent.currency or ''} {ent.price:.2f})".strip() if ent.price is not None else ""
                snippet = f"[{ent.schema_type}] {ent.name}{(' ' + price_txt) if price_txt else ''}: {ent.description[:140]}"
                results.append(SchemaSearchResult(entity=ent, score=score, grounding_snippet=snippet.strip()))

        results.sort(key=lambda r: (r.score, r.entity.name), reverse=True)
        return results[:top_k]

    def ask_mcp(
        self,
        query: str,
        schema_type: Optional[str] = None,
        max_price: Optional[float] = None,
        currency: Optional[str] = None,
        top_k: int = 5,
    ) -> Dict[str, Any]:
        """Emit an NLWeb citation-ready MCP tool response payload."""
        hits = self.search(query, schema_type=schema_type, max_price=max_price, currency=currency, top_k=top_k)
        nlweb_results = [h.to_nlweb_item() for h in hits]
        return {
            "query": query,
            "protocol": "nlweb-mcp",
            "total_indexed": len(self.entities),
            "results": nlweb_results,
            "content": [{"type": "text", "text": json.dumps(nlweb_results)}],
        }
