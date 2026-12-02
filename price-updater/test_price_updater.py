import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from github_actions_updater import BLOCKED_ADAPTERS, EXCLUDED_PRICE_CATALOGS, normalize, apply_offer, expire_stale_offers, main
from coverage_report import freshness_status

class PriceUpdaterTests(unittest.TestCase):
    def test_paid_or_permission_gated_sources_are_disabled(self):
        config_path = Path(__file__).resolve().parents[1] / "price-feeds.json"
        config = json.loads(config_path.read_text(encoding="utf-8"))
        sources = {source.get("id"): source for source in config.get("sources", [])}
        blocked = {
            "pricelens-eg-retailers",
            "apish-jumia-egypt",
            "apish-noon-egypt",
            "sama-link-store",
            "egid-egx-market-data",
            "open-prices-egypt-community",
            "raneen-eg-public-catalogue",
        }
        for source_id in blocked:
            self.assertIn(source_id, sources)
            self.assertFalse(sources[source_id].get("active", False), source_id)

    def test_disabled_adapters_are_hard_blocked_without_provider_requests(self):
        sources = [
            {"id": "blocked-" + adapter, "adapter": adapter, "active": True}
            for adapter in sorted(BLOCKED_ADAPTERS)
        ]
        with tempfile.TemporaryDirectory() as tmp:
            config_path = Path(tmp) / "price-feeds.json"
            config_path.write_text(json.dumps({"sources": sources}), encoding="utf-8")
            with patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": ""}):
                with patch("github_actions_updater.CONFIG", config_path):
                    with patch("github_actions_updater.load_catalogs", return_value={}):
                        with patch("github_actions_updater.expire_stale_offers", return_value=(0, 0)):
                            with patch("github_actions_updater.get_json") as mocked_get:
                                self.assertEqual(main(), 0)
                                mocked_get.assert_not_called()

    def setUp(self):
        self.product = {"id":"p1","name":"سامسونج جالاكسي A56","brand":"Samsung","price":100}
        self.index = {(normalize(self.product["name"]), normalize(self.product["brand"])):[("phones.json",self.product)]}

    def test_arabic_normalization(self):
        self.assertEqual(normalize("أَبْجَدِيَّة"), normalize("ابجديه"))

    def test_fuel_and_vehicle_lubricant_catalogs_are_excluded(self):
        self.assertIn("fuel.json", EXCLUDED_PRICE_CATALOGS)
        self.assertIn("car-oils-lubricants.json", EXCLUDED_PRICE_CATALOGS)

    def test_price_discovery_skips_restricted_catalog_items(self):
        from github_actions_updater import build_exact_index, build_search_candidates
        safe = {"name":"Wireless router AX55", "brand":"TP-Link"}
        restricted = {"name":"Medicine item", "brand":"Generic"}
        catalogs = {"electronics.json":{"products":[safe, restricted]}}
        index = build_exact_index(catalogs)
        self.assertIn((normalize("Wireless router AX55"), normalize("TP-Link")), index)
        self.assertNotIn((normalize("Medicine item"), normalize("Generic")), index)
        self.assertEqual(build_search_candidates(catalogs), [("Wireless router AX55", "TP-Link", safe)])

    def test_exact_unique_match_updates_price(self):
        ok = apply_offer(self.index, "سامسونج جالاكسي A56", "Samsung", 1234, "Store", "https://store.example/item", "2026-11-04 05:00 Cairo", "Test")
        self.assertTrue(ok)
        self.assertEqual(self.product["priceEGP"], 1234)


    def test_multiple_store_offers_are_preserved_and_cheapest_selected(self):
        first = apply_offer(self.index, "سامسونج جالاكسي A56", "Samsung", 1500, "Store A", "https://a.example/item", "now", "Provider A")
        second = apply_offer(self.index, "سامسونج جالاكسي A56", "Samsung", 1300, "Store B", "https://b.example/item", "now", "Provider B")
        self.assertTrue(first)
        self.assertTrue(second)
        self.assertEqual(self.product["priceEGP"], 1300)
        self.assertEqual(len(self.product["priceOffers"]), 2)
        self.assertEqual(self.product["priceOffers"][0]["merchant"], "Store B")

    def test_same_listing_refresh_does_not_duplicate_offer(self):
        apply_offer(self.index, "سامسونج جالاكسي A56", "Samsung", 1500, "Store A", "https://a.example/item", "day 1", "Provider A")
        apply_offer(self.index, "سامسونج جالاكسي A56", "Samsung", 1400, "Store A", "https://a.example/item", "day 2", "Provider A")
        self.assertEqual(len(self.product["priceOffers"]), 1)
        self.assertEqual(self.product["priceEGP"], 1400)


    def test_partial_name_is_rejected(self):
        self.assertFalse(apply_offer(self.index, "سامسونج A56", "Samsung", 1234, "Store", "https://store.example/item", "now", "Test"))

    def test_unknown_brand_is_rejected(self):
        self.assertFalse(apply_offer(self.index, "سامسونج جالاكسي A56", "Other", 1234, "Store", "https://store.example/item", "now", "Test"))

    def test_invalid_price_is_rejected(self):
        self.assertFalse(apply_offer(self.index, "سامسونج جالاكسي A56", "Samsung", -1, "Store", "https://store.example/item", "now", "Test"))

    def test_non_https_link_is_rejected(self):
        self.assertFalse(apply_offer(self.index, "سامسونج جالاكسي A56", "Samsung", 1234, "Store", "http://store.example/item", "now", "Test"))


    @patch.dict(os.environ, {"PRICELENS_API_KEY": "test-key"})
    def test_freshness_status_uses_the_lowest_offer_timestamp(self):
        from datetime import datetime, timezone
        product = {"priceOffers":[
            {"priceEGP":1200,"checkedAt":"2026-11-04T10:00:00Z"},
            {"priceEGP":1100,"checkedAt":"2026-10-01T10:00:00Z"}
        ]}
        self.assertEqual(
            freshness_status(product, now=datetime(2026,11,5,tzinfo=timezone.utc)),
            "stale"
        )

    def test_freshness_status_is_fresh_for_recent_lowest_offer(self):
        from datetime import datetime, timezone
        product = {"priceOffers":[
            {"priceEGP":1100,"checkedAt":"2026-11-04T10:00:00Z"}
        ]}
        self.assertEqual(
            freshness_status(product, now=datetime(2026,11,5,tzinfo=timezone.utc)),
            "fresh"
        )

    def test_freshness_status_marks_missing_timestamp_unknown(self):
        product = {"priceEGP":1200}
        self.assertEqual(freshness_status(product), "unknown")

    def test_expired_provider_offer_is_removed_and_provider_price_cleared(self):
        from datetime import datetime, timezone
        product = {
            "name":"سامسونج جالاكسي A56", "brand":"Samsung",
            "priceEGP":1234, "priceProvider":"Prices by PriceLens",
            "priceOffers":[{
                "merchant":"Store", "priceEGP":1234,
                "source":"https://store.example/item",
                "sourceLabel":"Prices by PriceLens",
                "checkedAt":"2026-10-01T10:00:00Z"
            }]
        }
        catalogs = {"phones.json":{"products":[product]}}
        expired, cleaned = expire_stale_offers(
            catalogs, now=datetime(2026,11,5,tzinfo=timezone.utc)
        )
        self.assertEqual((expired, cleaned), (1, 1))
        self.assertEqual(product["priceOffers"], [])
        self.assertNotIn("priceEGP", product)
        self.assertIn("غير متاح", product["priceStatus"])

    def test_recent_provider_offer_is_preserved(self):
        from datetime import datetime, timezone
        product = {
            "name":"سامسونج جالاكسي A56", "brand":"Samsung",
            "priceEGP":1234, "priceProvider":"Prices by PriceLens",
            "priceOffers":[{
                "merchant":"Store", "priceEGP":1234,
                "source":"https://store.example/item",
                "sourceLabel":"Prices by PriceLens",
                "checkedAt":"2026-11-04T10:00:00Z"
            }]
        }
        catalogs = {"phones.json":{"products":[product]}}
        expired, cleaned = expire_stale_offers(
            catalogs, now=datetime(2026,11,5,tzinfo=timezone.utc)
        )
        self.assertEqual((expired, cleaned), (0, 0))
        self.assertEqual(product["priceEGP"], 1234)

    def test_ambiguous_match_is_rejected(self):
        self.index[(normalize(self.product["name"]), normalize(self.product["brand"]))].append(("electronics.json", {"name":self.product["name"],"brand":"Samsung"}))
        self.assertFalse(apply_offer(self.index, "سامسونج جالاكسي A56", "Samsung", 1234, "Store", "https://store.example/item", "now", "Test"))




if __name__ == "__main__":
    unittest.main()
