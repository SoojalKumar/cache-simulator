import unittest

from src.cache_simulator import CacheConfig, parse_address_trace, simulate_cache


class CacheSimulatorTests(unittest.TestCase):
    def test_direct_mapped_reports_hits_after_reuse(self):
        config = CacheConfig(
            cache_type="direct",
            cache_size=16,
            block_size=4,
            nway=1,
        )
        addresses = [0x0, 0x4, 0x0]
        report = simulate_cache(config, addresses)

        self.assertEqual(report.summary.hits, 1)
        self.assertEqual(report.summary.misses, 2)
        self.assertEqual(report.results[-1].result, "HIT")

    def test_set_associative_uses_lru_behavior(self):
        config = CacheConfig(
            cache_type="set-associative",
            cache_size=16,
            block_size=4,
            nway=2,
        )
        addresses = [0x0, 0x8, 0x0, 0x10, 0x8]
        report = simulate_cache(config, addresses)

        self.assertEqual(
            [result.result for result in report.results],
            ["MISS", "MISS", "HIT", "MISS", "MISS"],
        )

    def test_unaligned_access_is_tracked(self):
        config = CacheConfig(
            cache_type="direct",
            cache_size=16,
            block_size=4,
            nway=1,
        )
        report = simulate_cache(config, [0x1, 0x4])

        self.assertEqual(report.summary.unaligned_accesses, 1)
        self.assertEqual(report.results[0].result, "UNALIGNED")


if __name__ == "__main__":
    unittest.main()
