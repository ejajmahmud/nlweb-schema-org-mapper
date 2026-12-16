"""CLI entrypoint for nlweb-schema-org-mapper."""
import argparse
import json
import sys
from pathlib import Path
from typing import List, Optional

from .core import SchemaMapperError, SchemaOrgCatalogIndex


def _demo_catalog() -> dict:
    return {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@id": "https://shop.example/p1",
                "@type": "Product",
                "name": "TrailRunner Waterproof Jacket",
                "description": "Lightweight breathable rain shell for mountain running",
                "keywords": ["running", "waterproof", "jacket"],
                "url": "https://shop.example/p1",
                "brand": {"@type": "Brand", "name": "SummitGear"},
                "offers": {"@type": "Offer", "price": "129.00", "priceCurrency": "USD"},
            },
            {
                "@id": "https://recipes.example/r1",
                "@type": "Recipe",
                "name": "Roasted Garlic Tomato Soup",
                "description": "Creamy weeknight tomato soup with basil",
                "url": "https://recipes.example/r1",
                "prepTime": "PT25M",
                "recipeIngredient": ["tomatoes", "garlic", "olive oil", "basil"],
            },
            {
                "@id": "https://help.example/faq",
                "@type": "FAQPage",
                "name": "Shipping & Returns FAQ",
                "description": "Answers about international delivery and 30-day returns",
                "url": "https://help.example/faq",
                "mainEntity": [
                    {
                        "@type": "Question",
                        "name": "Do you offer waterproof gear warranty?",
                        "acceptedAnswer": {"@type": "Answer", "text": "Yes, 2-year seam warranty."},
                    }
                ],
            },
        ],
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="nlweb-schema-org-mapper",
        description="Index Schema.org JSON-LD catalogs and emit NLWeb citation-ready MCP results.",
    )
    parser.add_argument("--demo", action="store_true", help="Run Schema.org @graph normalization and NLWeb MCP query demo")
    parser.add_argument("--catalog", type=str, help="Path to Schema.org JSON-LD catalog file")
    parser.add_argument("--query", type=str, default="waterproof running jacket", help="Natural-language query")
    parser.add_argument("--type", type=str, default=None, help="Optional Schema.org type filter")
    parser.add_argument("--max-price", type=float, default=None, help="Optional max price filter")
    parser.add_argument("--top-k", type=int, default=5, help="Max results to return")
    args = parser.parse_args(argv)

    if args.demo:
        idx = SchemaOrgCatalogIndex.from_jsonld(_demo_catalog())
        res = idx.ask_mcp("waterproof running jacket", schema_type="Product", max_price=150.0, top_k=3)
        print(json.dumps({"demo": True, "response": res}, indent=2))
        return 0

    if not args.catalog:
        parser.error("Provide --catalog <file.json> or --demo")

    try:
        doc = json.loads(Path(args.catalog).read_text(encoding="utf-8"))
        idx = SchemaOrgCatalogIndex.from_jsonld(doc)
        res = idx.ask_mcp(args.query, schema_type=args.type, max_price=args.max_price, top_k=args.top_k)
    except (OSError, json.JSONDecodeError, SchemaMapperError) as exc:
        print(json.dumps({"error": str(exc)}, indent=2), file=sys.stderr)
        return 1

    print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
