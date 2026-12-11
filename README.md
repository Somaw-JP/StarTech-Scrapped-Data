# Star Tech Product Scraper (Playwright)

Full-detail Playwright scraper for [https://www.startech.com.bd/](https://www.startech.com.bd/) that extracts complete product information and downloads all product gallery images locally.

## Extracted Fields

For each product, the scraper captures:
- `title`, `url`, `slug`, `scraped_at`
- `breadcrumbs`, `category`
- `price`, `price_numeric`, `regular_price`, `regular_price_numeric`, `old_price`, `price_options` (Cash Discount & EMI details)
- `status` (In Stock / Out Of Stock / Upcoming), `product_code`, `brand`
- `key_features`
- `specifications` (grouped by section headers from the specification tables)
- `description` (full product description)
- `questions` (Q&A entries), `reviews_summary`, `reviews`
- `image_urls` (full-resolution gallery URLs)
- `local_images` (relative paths to locally saved images under `output/images/<product_code>-<slug>/`)

Outputs are written to:
- `output/products.jsonl` (incremental, supports automatic resume)
- `output/products.json` (full structured JSON array)
- `output/products.csv` (spreadsheet-friendly export)
- `output/images/<product_code>-<slug>/01.webp`, `02.webp`, ...

## Setup

```powershell
pip install -r requirements.txt
python -m playwright install chromium
```

## Usage

Scrape the entire website in parallel (default: 60 visible headed browser windows):
```powershell
python scraper.py
```

Scrape a specific category (e.g., Desktops, limited to 2 pages):
```powershell
python scraper.py --category https://www.startech.com.bd/desktops --max-pages 2
```

Scrape specific product URL(s):
```powershell
python scraper.py --product https://www.startech.com.bd/asus-vivobook-16-d1652da-ryzen-r5-3501u-laptop
```

Or discover URLs via `sitemap.xml`:
```powershell
python scraper.py --sitemap
```

### Options
- `--max-pages N`: Limit pagination pages per category
- `--max-products N`: Limit total number of products to scrape
- `--concurrency N`: Number of parallel browser windows (default: `60`)
- `--delay SECONDS`: Delay between requests per worker (default: `0.3`)
- `--output DIR`: Output folder (default: `output`)
- `--no-images`: Skip downloading images locally
- `--no-resume`: Start fresh instead of resuming from `products.jsonl`
- `--headless`: Run Chromium in headless (hidden) mode instead of headed mode
