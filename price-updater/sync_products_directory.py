#!/usr/bin/env python3
"""Keep the static product directory aligned with its canonical detail records."""
import html
import json
import math
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA_PATH = ROOT / "products-data.json"
DIRECTORY_PATH = ROOT / "products" / "index.html"

ITEM_RE = re.compile(
    r'(?P<prefix><li><div><a href="/products/(?P<slug>[^/]+)/">)'
    r'(?P<name>.*?)'
    r'(?P<name_end></a><small>)'
    r'(?P<date>.*?)'
    r'(?P<date_end></small></div><strong>)'
    r'(?P<price>.*?)'
    r'(?P<price_end></strong>)',
    re.DOTALL,
)

EXCLUDED_CATEGORY_PARTS = (
    "أدوية", "دواء", "وقود", "زيوت السيارات", "شحوم", "أسهم", "أسلحة",
    "سلاح", "عقارات", "كحول", "تبغ", "مخدر", "مقامرة",
    "medicine", "fuel", "lubricant", "stock", "weapon", "alcohol",
    "tobacco", "drug", "gambling", "betting",
)


def format_price(value):
    if isinstance(value, dict):
        value = value.get("amount") or value.get("value")
    try:
        amount = float(str(value or "").replace(",", "").strip())
    except (TypeError, ValueError):
        return "السعر غير مسجل"
    if not math.isfinite(amount) or amount <= 0:
        return "السعر غير مسجل"
    formatted = f"{amount:,.2f}".rstrip("0").rstrip(".")
    return f"{formatted} جنيه"


def is_excluded_category(value):
    category = re.sub(r"\s*\(\d+\)\s*$", "", str(value or "")).strip().casefold()
    return any(part.casefold() in category for part in EXCLUDED_CATEGORY_PARTS)


def sync_html(html_text, products):
    by_slug = {}
    for product in products:
        slug = str(product.get("slug") or "").strip()
        if not slug:
            continue
        if slug in by_slug:
            raise ValueError(f"duplicate slug in products-data.json: {slug}")
        by_slug[slug] = product

    seen = set()
    stats = {
        "html_rows": 0,
        "updated_rows": 0,
        "updated_prices": 0,
        "updated_dates": 0,
        "skipped_name_mismatch": 0,
        "skipped_excluded": 0,
        "unknown_html_slugs": 0,
        "data_only_products": 0,
    }

    def replace_row(match):
        stats["html_rows"] += 1
        slug = match.group("slug")
        if slug in seen:
            raise ValueError(f"duplicate product slug in directory: {slug}")
        seen.add(slug)

        product = by_slug.get(slug)
        if product is None:
            stats["unknown_html_slugs"] += 1
            raise ValueError(f"directory slug absent from canonical data: {slug}")

        if is_excluded_category(product.get("category")):
            stats["skipped_excluded"] += 1
            return match.group(0)

        directory_name = html.unescape(match.group("name")).strip()
        canonical_name = str(product.get("name") or "").strip()
        if directory_name != canonical_name:
            stats["skipped_name_mismatch"] += 1
            return match.group(0)

        new_date = str(product.get("date") or "غير محدد")
        new_price = format_price(product.get("price"))
        old_date = match.group("date")
        old_price = match.group("price")

        if old_date != new_date:
            stats["updated_dates"] += 1
        if old_price != new_price:
            stats["updated_prices"] += 1
        if old_date != new_date or old_price != new_price:
            stats["updated_rows"] += 1

        return (
            match.group("prefix")
            + match.group("name")
            + match.group("name_end")
            + new_date
            + match.group("date_end")
            + new_price
            + match.group("price_end")
        )

    synced = ITEM_RE.sub(replace_row, html_text)
    if stats["html_rows"] == 0:
        raise ValueError("no product rows found in products/index.html")
    stats["data_only_products"] = len(set(by_slug) - seen)
    return synced, stats


def main():
    products = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    original = DIRECTORY_PATH.read_text(encoding="utf-8")
    synced, stats = sync_html(original, products)
    changed = synced != original
    if changed:
        DIRECTORY_PATH.write_text(synced, encoding="utf-8")
    stats["file_changed"] = changed
    print("PRODUCT_DIRECTORY_SYNC " + json.dumps(stats, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
