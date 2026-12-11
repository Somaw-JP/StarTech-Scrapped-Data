<h1 align="center"> StarTech Scrapped Data </h1>

<p align="center">
  Full product catalog dataset, Playwright scraper, and interactive search site for startech.com.bd.
</p>

<p align="center">
  <a href="https://somaw-jp.github.io/StarTech-Scrapped-Data/">
    <img alt="Live Search Site" src="https://img.shields.io/badge/Live_Site-Browse_26,581_Products-0ea5e9?style=for-the-badge">
  </a>
  <a href="https://github.com/Somaw-JP/StarTech-Scrapped-Data/releases/tag/v1.0.0">
    <img alt="Offline Images Archive" src="https://img.shields.io/badge/Images_Archive-1.02_GB_(7z)-fb923c?style=for-the-badge">
  </a>
</p>

## Table of Contents

- [Introduction](#introduction)
- [Features](#features)
- [Data Structure](#data-structure)
- [Usage](#usage)

## Introduction

[![Products](https://img.shields.io/badge/products-26,581-blue.svg?style=flat-square)](https://somaw-jp.github.io/StarTech-Scrapped-Data/)
[![Images](https://img.shields.io/badge/images-73,759_files-orange.svg?style=flat-square)](https://github.com/Somaw-JP/StarTech-Scrapped-Data/releases/tag/v1.0.0)
[![Python](https://img.shields.io/badge/python-3.12+-3776ab.svg?style=flat-square)](https://www.python.org/)
[![Playwright](https://img.shields.io/badge/playwright-async-2ead33.svg?style=flat-square)](https://playwright.dev/python/)

This repository holds 26,581 scraped products from [startech.com.bd](https://www.startech.com.bd/), an async Playwright scraper for refreshing the data, and a static web app under `docs/` for searching and inspecting products in the browser.

> [!NOTE]
> The 73,759 scraped `.webp` product images (1.02 GB) are hosted in the [v1.0.0 Release](https://github.com/Somaw-JP/StarTech-Scrapped-Data/releases/tag/v1.0.0) as `images.7z` rather than tracked in git.

## Features

A few things included in this repository:

* Instant client-side search across 26,581 products by title, brand, product code, category, or key specs
* Filters for category, brand, stock status, price range, and sorting
* Product detail modal with image gallery, pricing, grouped specification tables, and full descriptions
* Parallel Playwright scraper with automatic resume from `output/products.jsonl`
* Chunked JSON export (`docs/data/chunks/`) and full tabular export (`output/products.csv`)

## Data Structure

* `docs/` contains the GitHub Pages web explorer (`index.html`, `styles.css`, `app.js`), `search-index.json` (13.24 MB), and 27 chunk files (`docs/data/chunks/chunk_000.json` to `chunk_026.json`)
* `output/products.csv` contains the full dataset in CSV format (92.55 MB)
* `scraper.py` crawls categories in parallel and downloads product details and images locally
* `build_web_data.py` builds the search index and chunk files from `output/products.jsonl`

## Usage

- Clone the repository:
  ```powershell
  git clone https://github.com/Somaw-JP/StarTech-Scrapped-Data.git
  cd StarTech-Scrapped-Data
  ```
- Install Python dependencies and Chromium:
  ```powershell
  pip install -r requirements.txt
  python -m playwright install chromium
  ```
- Run the full-site scraper (resumes from `output/products.jsonl` if present):
  ```powershell
  python scraper.py
  ```
- Scrape a single category or specific product URLs:
  ```powershell
  python scraper.py --category https://www.startech.com.bd/desktops --concurrency 10 --headless
  python scraper.py --product https://www.startech.com.bd/asus-vivobook-16-d1652da-ryzen-r5-3501u-laptop
  ```
- Rebuild the web search index and chunks after a new scrape:
  ```powershell
  python build_web_data.py
  ```

| Flag | Default | Description |
| --- | --- | --- |
| `--all` | enabled | Crawl all categories from homepage navigation |
| `--category` | - | Scrape one or more category URLs |
| `--product` | - | Scrape one or more product URLs |
| `--sitemap` | - | Discover URLs from `sitemap.xml` |
| `--concurrency` | `60` | Parallel browser contexts |
| `--max-pages` | unlimited | Limit pagination pages per category |
| `--max-products` | unlimited | Limit total products to scrape |
| `--delay` | `0.3` | Delay in seconds between requests per worker |
| `--output` | `output` | Output directory for data and images |
| `--no-images` | off | Skip local image downloads |
| `--no-resume` | off | Ignore `output/products.jsonl` and start fresh |
| `--headless` | off | Run Chromium without visible windows |
