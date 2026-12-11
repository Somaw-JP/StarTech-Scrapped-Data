#!/usr/bin/env python3
"""
Build lightweight search index and chunked product detail JSON files
from output/products.jsonl for the interactive GitHub Pages website (docs/).
"""

import json
import math
from pathlib import Path

INPUT_JSONL = Path("output/products.jsonl")
DOCS_DATA_DIR = Path("docs/data")
CHUNKS_DIR = DOCS_DATA_DIR / "chunks"
CHUNK_SIZE = 1000


def main() -> None:
    if not INPUT_JSONL.exists():
        raise FileNotFoundError(f"Missing {INPUT_JSONL}")

    CHUNKS_DIR.mkdir(parents=True, exist_ok=True)

    products: list[dict] = []
    seen_urls: set[str] = set()
    with INPUT_JSONL.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            url = obj.get("url")
            if not url or url in seen_urls:
                continue
            seen_urls.add(url)
            products.append(obj)

    total = len(products)
    num_chunks = math.ceil(total / CHUNK_SIZE)
    search_index: list[dict] = []

    for chunk_idx in range(num_chunks):
        start = chunk_idx * CHUNK_SIZE
        end = min(start + CHUNK_SIZE, total)
        chunk_items = products[start:end]

        chunk_file = CHUNKS_DIR / f"chunk_{chunk_idx:03d}.json"
        chunk_file.write_text(
            json.dumps(chunk_items, ensure_ascii=False, separators=(",", ":")),
            encoding="utf-8",
        )

        for local_idx, prod in enumerate(chunk_items):
            imgs = prod.get("image_urls") or []
            kf = prod.get("key_features") or []
            search_index.append(
                {
                    "i": start + local_idx,
                    "ch": chunk_idx,
                    "li": local_idx,
                    "c": prod.get("product_code") or "",
                    "t": prod.get("title") or "",
                    "b": prod.get("brand") or "",
                    "cat": prod.get("category") or "",
                    "p": prod.get("price_numeric"),
                    "ps": prod.get("price") or "",
                    "rp": prod.get("regular_price") or "",
                    "s": prod.get("status") or "",
                    "img": imgs[0] if imgs else "",
                    "u": prod.get("url") or "",
                    "kf": " | ".join(kf[:4]),
                }
            )

    index_file = DOCS_DATA_DIR / "search-index.json"
    index_file.write_text(
        json.dumps(search_index, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )

    index_mb = index_file.stat().st_size / (1024 * 1024)
    print(f"Built {total} products into {num_chunks} chunks in {CHUNKS_DIR}")
    print(f"Search index: {index_file} ({index_mb:.2f} MB)")


if __name__ == "__main__":
    main()
