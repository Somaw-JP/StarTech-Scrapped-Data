#!/usr/bin/env python3
"""
Playwright-based full product scraper for https://www.startech.com.bd/

Extracts complete product details (title, pricing, stock status, product code,
brand, breadcrumbs, key features, full specifications table, description,
Q&A, reviews, and all gallery images) and saves product images locally.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse

from playwright.async_api import (
    APIRequestContext,
    BrowserContext,
    Page,
    Route,
    async_playwright,
)

BASE_URL = "https://www.startech.com.bd"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)
BLOCKED_DOMAINS = (
    "googletagmanager.com",
    "google-analytics.com",
    "doubleclick.net",
    "facebook.net",
    "connect.facebook.net",
    "googlesyndication.com",
    "hotjar.com",
    "clarity.ms",
)


def sanitize_filename(name: str, max_len: int = 80) -> str:
    """Sanitize a string so it is safe as a Windows/POSIX directory or file name."""
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name.strip())
    cleaned = re.sub(r"\s+", "-", cleaned)
    cleaned = re.sub(r"-{2,}", "-", cleaned).strip(".-_")
    return (cleaned[:max_len] or "item")


def parse_price_number(text: str | None) -> int | None:
    """Extract integer BDT amount from a price string like '20,999৳'."""
    if not text:
        return None
    m = re.search(r"[\d,]+", text)
    if not m:
        return None
    digits = m.group(0).replace(",", "")
    return int(digits) if digits.isdigit() else None


def build_page_url(base_url: str, page_num: int) -> str:
    """Return category URL with ?page=<page_num> query parameter."""
    parsed = urlparse(base_url)
    qs = parse_qs(parsed.query)
    if page_num <= 1:
        qs.pop("page", None)
    else:
        qs["page"] = [str(page_num)]
    new_query = urlencode(qs, doseq=True)
    return urlunparse(parsed._replace(query=new_query))


async def block_trackers(route: Route) -> None:
    """Abort third-party analytics/ad requests to speed up page loads."""
    url = route.request.url
    if any(domain in url for domain in BLOCKED_DOMAINS):
        await route.abort()
        return
    await route.continue_()


async def goto_with_retry(
    page: Page,
    url: str,
    retries: int = 5,
    timeout_ms: int = 30000,
) -> bool:
    """Navigate to url with retries and exponential backoff (extra wait on HTTP 429)."""
    for attempt in range(1, retries + 1):
        try:
            resp = await page.goto(
                url, wait_until="domcontentloaded", timeout=timeout_ms
            )
            if resp and resp.status < 400:
                return True
            status = resp.status if resp else "no-response"
            print(f"[warn] {url} returned status {status} (attempt {attempt}/{retries})")
            if resp and resp.status == 429:
                await asyncio.sleep(3.0 * attempt)
                continue
        except Exception as exc:
            print(f"[warn] Error loading {url} (attempt {attempt}/{retries}): {exc}")
        await asyncio.sleep(1.5 * attempt)
    return False


async def discover_categories(page: Page) -> list[str]:
    """Discover category URLs from the Star Tech homepage navigation menu."""
    ok = await goto_with_retry(page, BASE_URL)
    if not ok:
        raise RuntimeError(f"Failed to load homepage {BASE_URL}")

    urls: list[str] = await page.evaluate(
        """(baseUrl) => {
            const links = Array.from(document.querySelectorAll('nav a, .navbar a, #main-nav a'));
            const seen = new Set();
            const skipPatterns = ['/account', '/cart', '/checkout', '/compare', '/wishlist', '/login', '/register', '/offer', '/information', '/tool/', '/pc_builder'];
            const out = [];
            for (const a of links) {
                const href = (a.href || '').split('#')[0].split('?')[0].replace(/\\/$/, '');
                if (!href.startsWith(baseUrl + '/')) continue;
                if (skipPatterns.some(p => href.includes(p))) continue;
                if (!seen.has(href)) {
                    seen.add(href);
                    out.push(href);
                }
            }
            return out;
        }""",
        BASE_URL,
    )
    return urls


async def discover_products_from_category(
    page: Page,
    category_url: str,
    max_pages: int | None = None,
) -> list[str]:
    """Collect all product URLs from a paginated Star Tech category page."""
    product_urls: list[str] = []
    seen: set[str] = set()
    page_num = 1

    while True:
        if max_pages is not None and page_num > max_pages:
            break

        url = build_page_url(category_url, page_num)
        ok = await goto_with_retry(page, url)
        if not ok:
            break

        data = await page.evaluate(
            """() => {
                const items = Array.from(document.querySelectorAll('.p-item .p-item-name a, .p-item h4 a, .product-thumb .name a'));
                const links = items.map(a => (a.href || '').split('#')[0]).filter(Boolean);
                const nextLinks = Array.from(document.querySelectorAll('.pagination a')).map(a => ({
                    text: a.innerText.trim().toUpperCase(),
                    href: a.href || ''
                }));
                const hasNext = nextLinks.some(l => l.text === 'NEXT' && l.href);
                return { links, hasNext };
            }"""
        )

        new_count = 0
        for link in data["links"]:
            if link not in seen:
                seen.add(link)
                product_urls.append(link)
                new_count += 1

        print(
            f"[crawl] {url} -> {len(data['links'])} items ({new_count} new)"
        )

        if new_count == 0 or not data["hasNext"]:
            break
        page_num += 1

    return product_urls


async def discover_categories_parallel(
    browser: Any,
    categories: list[str],
    concurrency: int,
    max_pages: int | None = None,
    max_products: int | None = None,
) -> list[str]:
    """Crawl multiple category URLs in parallel using worker browser contexts."""
    cat_queue: asyncio.Queue[str] = asyncio.Queue()
    for c in categories:
        cat_queue.put_nowait(c)

    seen_products: set[str] = set()
    all_products: list[str] = []
    lock = asyncio.Lock()

    async def cat_worker() -> None:
        ctx = await browser.new_context(
            user_agent=USER_AGENT,
            viewport={"width": 1280, "height": 800},
        )
        await ctx.route("**/*", block_trackers)
        page = await ctx.new_page()
        try:
            while True:
                if max_products is not None and len(all_products) >= max_products:
                    break
                try:
                    cat_url = cat_queue.get_nowait()
                except asyncio.QueueEmpty:
                    break
                try:
                    found = await discover_products_from_category(
                        page, cat_url, max_pages=max_pages
                    )
                    async with lock:
                        for u in found:
                            if u not in seen_products:
                                seen_products.add(u)
                                all_products.append(u)
                except Exception as exc:
                    print(f"[warn] Failed category {cat_url}: {exc}")
                finally:
                    cat_queue.task_done()
        finally:
            await ctx.close()

    workers = [asyncio.create_task(cat_worker()) for _ in range(max(1, concurrency))]
    await asyncio.gather(*workers)
    return all_products


async def discover_urls_from_sitemap(
    request_ctx: APIRequestContext,
) -> list[str]:
    """Fetch sitemap.xml and extract candidate URLs (filtering obvious non-product paths)."""
    resp = await request_ctx.get(f"{BASE_URL}/sitemap.xml", timeout=60000)
    if not resp.ok:
        raise RuntimeError(f"Failed to fetch sitemap.xml: HTTP {resp.status}")
    xml_text = await resp.text()
    locs = re.findall(r"<loc>(https://www\.startech\.com\.bd/[^<]+)</loc>", xml_text)
    # Deduplicate preserving order
    seen: set[str] = set()
    out: list[str] = []
    for loc in locs:
        clean = loc.strip()
        if clean not in seen and clean != f"{BASE_URL}/":
            seen.add(clean)
            out.append(clean)
    return out


async def extract_product_details(page: Page, url: str) -> dict[str, Any] | None:
    """Visit a product page and extract all structured product details."""
    ok = await goto_with_retry(page, url)
    if not ok:
        return None

    raw = await page.evaluate(
        """() => {
            const titleEl = document.querySelector('h1');
            if (!titleEl) return null;

            // Breadcrumbs (skip duplicate text nodes inside nested elements)
            const breadcrumbs = [];
            for (const li of document.querySelectorAll('.breadcrumb li')) {
                const txt = li.innerText.trim();
                if (txt && txt.toLowerCase() !== 'home') {
                    breadcrumbs.push(txt);
                }
            }

            // Key-value summary table (Price, Regular Price, Status, Product Code, Brand)
            const summaryInfo = {};
            for (const tr of document.querySelectorAll('.product-info-table tr')) {
                const cells = tr.querySelectorAll('td, th');
                if (cells.length >= 2) {
                    const key = cells[0].innerText.trim().replace(/:$/, '');
                    const val = cells[1].innerText.trim();
                    if (key) summaryInfo[key] = val;
                }
            }

            // Scoped price elements inside .pd-summary (avoids picking up related products)
            const summaryRoot = document.querySelector('.pd-summary') || document;
            const currentPriceEl = summaryRoot.querySelector('.product-price ins, .product-price');
            const oldPriceEl = summaryRoot.querySelector('.product-price del, .product-info-table .price-old');
            const regularPriceEl = summaryRoot.querySelector('.product-regular-price');

            // Price options (Cash Discount vs EMI)
            const priceOptions = Array.from(
                summaryRoot.querySelectorAll('.product-price-options .p-wrap')
            ).map(el => el.innerText.replace(/\\s+/g, ' ').trim());

            // Key features
            const keyFeatures = Array.from(
                summaryRoot.querySelectorAll('.short-description li')
            ).map(li => li.innerText.trim()).filter(Boolean);
            const shortDescRaw = summaryRoot.querySelector('.short-description')?.innerText?.trim() || '';

            // Specifications grouped by section headers
            const specifications = {};
            const specRoot = document.querySelector('#specification');
            if (specRoot) {
                for (const table of specRoot.querySelectorAll('table')) {
                    let currentSection = 'General';
                    for (const tr of table.querySelectorAll('tr')) {
                        const isThead = Boolean(tr.closest('thead'));
                        const headingCell = tr.querySelector('td.heading-row, th');
                        const tds = tr.querySelectorAll('td');
                        if (isThead || (headingCell && tds.length <= 1)) {
                            const secName = (headingCell ? headingCell.innerText : tr.innerText).trim();
                            if (secName) {
                                currentSection = secName;
                                if (!specifications[currentSection]) {
                                    specifications[currentSection] = {};
                                }
                            }
                            continue;
                        }
                        if (tds.length >= 2) {
                            if (!specifications[currentSection]) {
                                specifications[currentSection] = {};
                            }
                            const k = tds[0].innerText.trim();
                            const v = tds[1].innerText.trim();
                            if (k) specifications[currentSection][k] = v;
                        }
                    }
                }
            }

            // Full description
            const descEl = document.querySelector('#description .full-description, #description');
            const description = descEl ? descEl.innerText.replace(/^Description\\s*/i, '').trim() : '';

            // Questions & Answers
            const questions = Array.from(
                document.querySelectorAll('#ask-question .question-wrap, #ask-question .q-item')
            ).map(q => q.innerText.replace(/\\s+/g, ' ').trim()).filter(Boolean);

            // Reviews
            const reviewsCountText = document.querySelector('#write-review h2, #write-review .section-head')?.innerText?.trim() || '';
            const reviews = Array.from(
                document.querySelectorAll('#write-review .review-wrap, #write-review .review-item')
            ).map(r => r.innerText.replace(/\\s+/g, ' ').trim()).filter(Boolean);

            // Full-res product gallery images (prefer a.thumbnail href, then .main-img src)
            const imageUrls = [];
            const seenImgs = new Set();
            const addImg = (u) => {
                if (!u || !u.startsWith('http')) return;
                if (!seenImgs.has(u)) {
                    seenImgs.add(u);
                    imageUrls.push(u);
                }
            };
            const mainImg = document.querySelector('.product-images .main-img');
            if (mainImg) addImg(mainImg.src || mainImg.getAttribute('data-src'));
            for (const a of document.querySelectorAll('.product-images a.thumbnail, .thumbnails a.thumbnail')) {
                addImg(a.href);
            }
            for (const img of document.querySelectorAll('.product-images img, .thumbnails img')) {
                addImg(img.getAttribute('data-src') || img.src);
            }

            return {
                title: titleEl.innerText.trim(),
                breadcrumbs,
                summaryInfo,
                currentPriceText: currentPriceEl ? currentPriceEl.innerText.trim() : null,
                oldPriceText: oldPriceEl ? oldPriceEl.innerText.trim() : null,
                regularPriceText: regularPriceEl ? regularPriceEl.innerText.trim() : null,
                priceOptions,
                keyFeatures,
                shortDescRaw,
                specifications,
                description,
                questions,
                reviewsCountText,
                reviews,
                imageUrls,
            };
        }"""
    )

    if not raw or not raw.get("title"):
        return None

    # Skip non-product pages if neither summaryInfo nor specifications nor imageUrls exist
    if not raw["summaryInfo"] and not raw["specifications"] and not raw["imageUrls"]:
        return None

    summary = raw["summaryInfo"]
    price_str = raw["currentPriceText"] or summary.get("Price")
    # If price_str contains both new and old concatenated (e.g. "20,999৳26,400৳"), take first price
    first_price_match = re.search(r"[\d,]+\s*৳", price_str or "")
    clean_price_str = first_price_match.group(0).replace(" ", "") if first_price_match else price_str

    regular_str = raw["regularPriceText"] or summary.get("Regular Price")
    slug = urlparse(url).path.strip("/").split("/")[-1] or "product"
    product_code = summary.get("Product Code")

    # Filter out 74x74 thumbnails if the corresponding 500x500 (or larger) image is already present
    filtered_imgs: list[str] = []
    img_set = set(raw["imageUrls"])
    for img_url in raw["imageUrls"]:
        if "-74x74." in img_url:
            larger = img_url.replace("-74x74.", "-500x500.")
            if larger in img_set:
                continue
        filtered_imgs.append(img_url)

    return {
        "url": url,
        "slug": slug,
        "scraped_at": datetime.now(timezone.utc).isoformat(),
        "title": raw["title"],
        "breadcrumbs": raw["breadcrumbs"],
        "category": " > ".join(raw["breadcrumbs"][:-1]) if len(raw["breadcrumbs"]) > 1 else "",
        "price": clean_price_str,
        "price_numeric": parse_price_number(clean_price_str),
        "regular_price": regular_str,
        "regular_price_numeric": parse_price_number(regular_str),
        "old_price": raw["oldPriceText"],
        "status": summary.get("Status"),
        "product_code": product_code,
        "brand": summary.get("Brand"),
        "price_options": raw["priceOptions"],
        "key_features": raw["keyFeatures"] or [
            line.strip()
            for line in raw["shortDescRaw"].splitlines()
            if line.strip() and line.strip() not in ("Key Features", "View More Info")
        ],
        "specifications": raw["specifications"],
        "description": raw["description"],
        "questions": raw["questions"],
        "reviews_summary": raw["reviewsCountText"],
        "reviews": raw["reviews"],
        "image_urls": filtered_imgs,
        "local_images": [],
    }


async def download_product_images(
    request_ctx: APIRequestContext,
    product: dict[str, Any],
    output_dir: Path,
) -> list[str]:
    """Download all product images locally and return relative file paths."""
    image_urls: list[str] = product.get("image_urls") or []
    if not image_urls:
        return []

    folder_name = sanitize_filename(
        f"{product['product_code']}-{product['slug']}"
        if product.get("product_code")
        else product["slug"]
    )
    img_dir = output_dir / "images" / folder_name
    img_dir.mkdir(parents=True, exist_ok=True)

    local_paths: list[str] = []
    for idx, img_url in enumerate(image_urls, start=1):
        ext = Path(urlparse(img_url).path).suffix.lower()
        if ext not in {".jpg", ".jpeg", ".png", ".webp", ".gif", ".avif"}:
            ext = ".webp"
        filename = f"{idx:02d}{ext}"
        dest = img_dir / filename
        rel_path = str(Path("images") / folder_name / filename).replace("\\", "/")

        if dest.exists() and dest.stat().st_size > 0:
            local_paths.append(rel_path)
            continue

        for attempt in range(1, 4):
            try:
                resp = await request_ctx.get(img_url, timeout=25000)
                if resp.ok:
                    data = await resp.body()
                    if data:
                        dest.write_bytes(data)
                        local_paths.append(rel_path)
                        break
            except Exception as exc:
                if attempt == 3:
                    print(f"[warn] Failed to download {img_url}: {exc}")
                await asyncio.sleep(0.8 * attempt)

    return local_paths


def load_existing_jsonl(jsonl_path: Path) -> dict[str, dict[str, Any]]:
    """Load previously scraped records keyed by product URL for resume support."""
    records: dict[str, dict[str, Any]] = {}
    if not jsonl_path.exists():
        return records
    with jsonl_path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
                if isinstance(obj, dict) and obj.get("url"):
                    records[obj["url"]] = obj
            except json.JSONDecodeError:
                continue
    return records


def export_final_formats(records: list[dict[str, Any]], output_dir: Path) -> None:
    """Write consolidated products.json and products.csv files."""
    json_path = output_dir / "products.json"
    with json_path.open("w", encoding="utf-8") as f:
        json.dump(records, f, indent=2, ensure_ascii=False)

    csv_path = output_dir / "products.csv"
    fieldnames = [
        "product_code",
        "title",
        "brand",
        "category",
        "price",
        "price_numeric",
        "regular_price",
        "regular_price_numeric",
        "old_price",
        "status",
        "url",
        "key_features",
        "specifications_json",
        "description",
        "image_urls",
        "local_images",
        "scraped_at",
    ]
    rows = [
        {
            "product_code": rec.get("product_code") or "",
            "title": rec.get("title") or "",
            "brand": rec.get("brand") or "",
            "category": rec.get("category") or "",
            "price": rec.get("price") or "",
            "price_numeric": rec.get("price_numeric") or "",
            "regular_price": rec.get("regular_price") or "",
            "regular_price_numeric": rec.get("regular_price_numeric") or "",
            "old_price": rec.get("old_price") or "",
            "status": rec.get("status") or "",
            "url": rec.get("url") or "",
            "key_features": " | ".join(rec.get("key_features") or []),
            "specifications_json": json.dumps(
                rec.get("specifications") or {}, ensure_ascii=False
            ),
            "description": rec.get("description") or "",
            "image_urls": " | ".join(rec.get("image_urls") or []),
            "local_images": " | ".join(rec.get("local_images") or []),
            "scraped_at": rec.get("scraped_at") or "",
        }
        for rec in records
    ]
    try:
        with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)
    except PermissionError:
        fallback_csv = output_dir / "products_latest.csv"
        with fallback_csv.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)
        print(
            f"[warn] {csv_path} is locked (open in another program); "
            f"wrote CSV to {fallback_csv} instead."
        )


async def run_scraper(args: argparse.Namespace) -> None:
    """Orchestrate URL discovery, concurrent product scraping, and image saving."""
    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)
    jsonl_path = output_dir / "products.jsonl"

    if args.no_resume and jsonl_path.exists():
        jsonl_path.unlink()
    existing = {} if args.no_resume else load_existing_jsonl(jsonl_path)
    if existing:
        print(f"[resume] Loaded {len(existing)} already-scraped products from {jsonl_path}")

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=args.headless)
        target_urls: list[str] = []

        if args.product:
            target_urls = list(dict.fromkeys(args.product))
        elif args.category:
            target_urls = await discover_categories_parallel(
                browser,
                args.category,
                concurrency=args.concurrency,
                max_pages=args.max_pages,
                max_products=args.max_products,
            )
        elif args.sitemap:
            ctx = await browser.new_context(user_agent=USER_AGENT)
            try:
                print("[crawl] Fetching product/page URLs from sitemap.xml...")
                target_urls = await discover_urls_from_sitemap(ctx.request)
            finally:
                await ctx.close()
        else:
            # Default: --all (discover categories from homepage nav and crawl them in parallel)
            ctx = await browser.new_context(
                user_agent=USER_AGENT,
                viewport={"width": 1280, "height": 800},
            )
            await ctx.route("**/*", block_trackers)
            discovery_page = await ctx.new_page()
            try:
                print("[crawl] Discovering categories from homepage...")
                categories = await discover_categories(discovery_page)
                print(
                    f"[crawl] Found {len(categories)} category links; "
                    f"crawling in parallel with {args.concurrency} browsers..."
                )
            finally:
                await ctx.close()

            target_urls = await discover_categories_parallel(
                browser,
                categories,
                concurrency=args.concurrency,
                max_pages=args.max_pages,
                max_products=args.max_products,
            )

        # Deduplicate and apply --max-products
        target_urls = list(dict.fromkeys(target_urls))
        if args.max_products is not None:
            target_urls = target_urls[: args.max_products]

        pending_urls = [u for u in target_urls if u not in existing]
        print(
            f"[scrape] Total target URLs: {len(target_urls)} | "
            f"Pending: {len(pending_urls)} | Concurrency: {args.concurrency} "
            f"({'headless' if args.headless else 'headed'})"
        )

        if pending_urls:
            queue: asyncio.Queue[str] = asyncio.Queue()
            for u in pending_urls:
                queue.put_nowait(u)

            write_lock = asyncio.Lock()
            completed = 0

            async def worker(worker_id: int) -> None:
                nonlocal completed
                ctx: BrowserContext = await browser.new_context(
                    user_agent=USER_AGENT,
                    viewport={"width": 1280, "height": 800},
                )
                await ctx.route("**/*", block_trackers)
                page = await ctx.new_page()
                try:
                    while True:
                        try:
                            url = queue.get_nowait()
                        except asyncio.QueueEmpty:
                            break

                        try:
                            product = await extract_product_details(page, url)
                            if product:
                                if not args.no_images:
                                    product["local_images"] = (
                                        await download_product_images(
                                            ctx.request, product, output_dir
                                        )
                                    )
                                async with write_lock:
                                    existing[url] = product
                                    with jsonl_path.open("a", encoding="utf-8") as f:
                                        f.write(
                                            json.dumps(product, ensure_ascii=False)
                                            + "\n"
                                        )
                                    completed += 1
                                    print(
                                        f"[ok {completed}/{len(pending_urls)}] "
                                        f"{product['title']} "
                                        f"({len(product['local_images'])} imgs)"
                                    )
                            else:
                                print(f"[skip] Not a product page or empty: {url}")
                        except Exception as exc:
                            print(f"[error] Worker {worker_id} failed on {url}: {exc}")
                        finally:
                            queue.task_done()
                            if args.delay > 0:
                                await asyncio.sleep(args.delay)
                finally:
                    await ctx.close()

            workers = [
                asyncio.create_task(worker(i + 1))
                for i in range(max(1, args.concurrency))
            ]
            await asyncio.gather(*workers)

        await browser.close()

    all_records = list(existing.values())
    export_final_formats(all_records, output_dir)
    print(
        f"\n[done] Saved {len(all_records)} products to:\n"
        f"  - {output_dir / 'products.json'}\n"
        f"  - {output_dir / 'products.csv'}\n"
        f"  - {output_dir / 'products.jsonl'}\n"
        f"  - {output_dir / 'images'}/"
    )


def build_arg_parser() -> argparse.ArgumentParser:
    """Create CLI argument parser."""
    parser = argparse.ArgumentParser(
        description="Playwright scraper for https://www.startech.com.bd/"
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--all",
        action="store_true",
        help="Crawl all categories from homepage navigation (default if no mode specified)",
    )
    mode.add_argument(
        "--category",
        nargs="+",
        help="One or more category URLs to scrape (e.g. https://www.startech.com.bd/desktops)",
    )
    mode.add_argument(
        "--product",
        nargs="+",
        help="One or more specific product URLs to scrape",
    )
    mode.add_argument(
        "--sitemap",
        action="store_true",
        help="Discover URLs from sitemap.xml",
    )

    parser.add_argument(
        "--max-pages",
        type=int,
        default=None,
        help="Max pagination pages per category",
    )
    parser.add_argument(
        "--max-products",
        type=int,
        default=None,
        help="Max total products to scrape",
    )
    parser.add_argument(
        "--concurrency",
        type=int,
        default=60,
        help="Number of parallel browser windows (default: 60)",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=0.3,
        help="Polite delay in seconds between requests per worker (default: 0.3)",
    )
    parser.add_argument(
        "--output",
        default="output",
        help="Output directory for JSON/CSV/images (default: output)",
    )
    parser.add_argument(
        "--no-images",
        action="store_true",
        help="Skip downloading product images locally",
    )
    parser.add_argument(
        "--no-resume",
        action="store_true",
        help="Ignore existing output/products.jsonl and scrape from scratch",
    )
    parser.add_argument(
        "--headless",
        action="store_true",
        help="Run Chromium in headless (hidden) mode instead of visible headed windows",
    )
    return parser


def main() -> None:
    parser = build_arg_parser()
    args = parser.parse_args()
    try:
        asyncio.run(run_scraper(args))
    except KeyboardInterrupt:
        print("\n[interrupted] Progress saved to products.jsonl. Re-run to resume.")
        sys.exit(130)


if __name__ == "__main__":
    main()
