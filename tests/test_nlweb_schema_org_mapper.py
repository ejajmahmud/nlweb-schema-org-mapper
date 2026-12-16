"""Unit tests for nlweb-schema-org-mapper."""
import io
import json
import unittest
from contextlib import redirect_stdout

from nlweb_schema_org_mapper import SchemaMapperError, SchemaOrgCatalogIndex, normalize_jsonld_entities
from nlweb_schema_org_mapper.cli import main as cli_main


class TestNlwebSchemaOrgMapper(unittest.TestCase):
    def test_normalizes_graph_and_id_references(self) -> None:
        doc = {
            "@context": "https://schema.org",
            "@graph": [
                {"@id": "#brand1", "@type": "Brand", "name": "NordicBrew"},
                {
                    "@id": "#prod1",
                    "@type": "Product",
                    "name": "Electric Pour-Over Kettle",
                    "description": "Precision temperature kettle for coffee",
                    "brand": {"@id": "#brand1"},
                    "offers": {"@type": "Offer", "price": "89.50", "priceCurrency": "USD"},
                },
                {
                    "@id": "#faq1",
                    "@type": "FAQPage",
                    "description": "Common warranty questions",
                    "mainEntity": [
                        {"@type": "Question", "name": "How long is the warranty?", "acceptedAnswer": {"@type": "Answer", "text": "2 years."}}
                    ],
                },
            ],
        }
        entities = normalize_jsonld_entities(doc)
        self.assertEqual(len(entities), 2)
        self.assertEqual(entities[0].metadata["brand"], "NordicBrew")
        self.assertEqual(entities[0].price, 89.5)
        self.assertEqual(entities[1].metadata["qa_count"], 1)

    def test_bm25_field_weighting_and_price_filter(self) -> None:
        docs = [
            {
                "@type": "Product",
                "name": "Budget Espresso Machine",
                "description": "Compact coffee brewer",
                "url": "https://shop.example/budget",
                "offers": {"price": "99", "priceCurrency": "USD"},
            },
            {
                "@type": "Product",
                "name": "Pro Barista Espresso Machine",
                "description": "Dual boiler commercial brewer",
                "url": "https://shop.example/pro",
                "offers": {"price": "1200", "priceCurrency": "USD"},
            },
        ]
        idx = SchemaOrgCatalogIndex.from_jsonld(docs)
        mcp_resp = idx.ask_mcp("espresso machine", schema_type="Product", max_price=200.0, currency="USD")
        self.assertEqual(len(mcp_resp["results"]), 1)
        self.assertEqual(mcp_resp["results"][0]["name"], "Budget Espresso Machine")
        self.assertEqual(mcp_resp["protocol"], "nlweb-mcp")

    def test_empty_query_or_bad_type_raises(self) -> None:
        idx = SchemaOrgCatalogIndex.from_jsonld({"@type": "Article", "name": "MCP Spec Guide", "description": "Overview"})
        with self.assertRaises(SchemaMapperError):
            idx.search("   ")
        with self.assertRaises(SchemaMapperError):
            idx.search("guide", schema_type="UnknownType")

    def test_cli_demo_returns_nlweb_payload(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = cli_main(["--demo"])
        self.assertEqual(rc, 0)
        parsed = json.loads(buf.getvalue())
        self.assertTrue(parsed["demo"])
        self.assertEqual(parsed["response"]["results"][0]["name"], "TrailRunner Waterproof Jacket")


if __name__ == "__main__":
    unittest.main()
