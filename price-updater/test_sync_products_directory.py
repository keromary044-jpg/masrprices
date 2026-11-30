import unittest

from sync_products_directory import format_price, sync_html


def row(slug, name, date="2026-11-01", price="100 جنيه"):
    return (
        f'<li><div><a href="/products/{slug}/">{name}</a>'
        f'<small>{date}</small></div><strong>{price}</strong>'
        '<a class="source" href="https://example.com">المصدر</a></li>'
    )


class ProductDirectorySyncTests(unittest.TestCase):
    def test_exact_match_updates_price_and_date(self):
        source = row("phone-a", "Phone A")
        products = [{"slug": "phone-a", "name": "Phone A", "price": 1250, "date": "2026-11-29", "category": "الموبايلات"}]
        updated, stats = sync_html(source, products)
        self.assertIn("<small>2026-11-29</small>", updated)
        self.assertIn("<strong>1,250 جنيه</strong>", updated)
        self.assertIn('href="https://example.com"', updated)
        self.assertEqual(stats["updated_rows"], 1)

    def test_html_entities_match_canonical_name(self):
        source = row("care", "Care &amp; More")
        products = [{"slug": "care", "name": "Care & More", "price": 50, "date": "2026-11-28", "category": "العناية الشخصية"}]
        updated, stats = sync_html(source, products)
        self.assertIn("<small>2026-11-28</small>", updated)
        self.assertEqual(stats["skipped_name_mismatch"], 0)

    def test_name_mismatch_is_skipped_to_avoid_variant_mixup(self):
        source = row("plan", "WE OneHome 150GB")
        products = [{"slug": "plan", "name": "WE Space Mega 250GB", "price": 300, "date": "2026-11-29", "category": "خدمات الاتصالات"}]
        updated, stats = sync_html(source, products)
        self.assertEqual(updated, source)
        self.assertEqual(stats["skipped_name_mismatch"], 1)

    def test_excluded_categories_are_not_updated(self):
        source = row("fuel-item", "Fuel item")
        products = [{"slug": "fuel-item", "name": "Fuel item", "price": 20, "date": "2026-11-29", "category": "الوقود ومشتقاته"}]
        updated, stats = sync_html(source, products)
        self.assertEqual(updated, source)
        self.assertEqual(stats["skipped_excluded"], 1)

    def test_missing_or_zero_price_is_not_displayed_as_paid(self):
        self.assertEqual(format_price(None), "السعر غير مسجل")
        self.assertEqual(format_price(0), "السعر غير مسجل")
        source = row("no-price", "No price", price="10 جنيه")
        products = [{"slug": "no-price", "name": "No price", "price": 0, "date": "2026-11-29", "category": "الكتب"}]
        updated, _ = sync_html(source, products)
        self.assertIn("<strong>السعر غير مسجل</strong>", updated)

    def test_unknown_html_slug_fails_closed(self):
        with self.assertRaises(ValueError):
            sync_html(row("missing", "Missing"), [])


if __name__ == "__main__":
    unittest.main()
