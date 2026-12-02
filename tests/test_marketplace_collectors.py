import unittest

from scripts.marketplace_collectors import (
    CollectionResult,
    CollectorRegistry,
    DisabledCollector,
    MARKETPLACES,
    MarketplaceCollector,
    default_registry,
)


class FakeCollector(MarketplaceCollector):
    marketplace = "shopee"

    def collect(self):
        return CollectionResult(
            marketplace=self.marketplace,
            status="success",
            observations=[{"external_id": "123456"}],
        )


class MarketplaceCollectorTests(unittest.TestCase):
    def test_default_registry_disables_every_marketplace(self):
        results = default_registry().collect_all()
        self.assertEqual([r.marketplace for r in results], list(MARKETPLACES))
        self.assertTrue(all(r.status == "disabled" for r in results))
        self.assertTrue(all(r.items_seen == 0 for r in results))

    def test_disabled_collector_does_not_produce_observations(self):
        result = DisabledCollector("amazon").collect()
        self.assertEqual(result.status, "disabled")
        self.assertEqual(result.observations, [])

    def test_explicit_adapter_can_be_registered(self):
        registry = CollectorRegistry()
        registry.register(FakeCollector())
        result = registry.get("shopee").collect()
        self.assertEqual(result.status, "success")
        self.assertEqual(result.items_seen, 1)
        self.assertEqual(registry.get("amazon").collect().status, "disabled")

    def test_unsupported_marketplace_is_rejected(self):
        with self.assertRaises(ValueError):
            DisabledCollector("magalu")

    def test_duplicate_adapter_is_rejected(self):
        registry = CollectorRegistry()
        registry.register(FakeCollector())
        with self.assertRaisesRegex(ValueError, "Já existe"):
            registry.register(FakeCollector())


if __name__ == "__main__":
    unittest.main()
