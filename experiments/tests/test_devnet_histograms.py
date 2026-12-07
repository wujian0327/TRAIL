from pathlib import Path
import sys
import unittest

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'experiments'))
from devnet_metrics import histogram_quantiles


class DevnetHistogramTests(unittest.TestCase):
    def test_histogram_quantiles_use_window_event_count_and_interpolate(self):
        result=histogram_quantiles([dict(le=.01,count=10),dict(le=.02,count=20),dict(le='+Inf',count=20)],20)
        self.assertAlmostEqual(result['p95_estimate_ms'],19.)
        self.assertAlmostEqual(result['p99_estimate_ms'],19.8)
        self.assertEqual(result['sample_count'],20)
        self.assertEqual((result['p99_bucket_lower_ms'],result['p99_bucket_upper_ms']),(10.,20.))

    def test_bad_histograms_are_rejected_instead_of_silently_repaired(self):
        for buckets,count in [
            ([dict(le=.01,count=12),dict(le='+Inf',count=10)],10),
            ([dict(le=.01,count=-1),dict(le='+Inf',count=10)],10),
            ([dict(le=.01,count=5),dict(le='+Inf',count=10)],11),
            ([dict(le=.01,count=5),dict(le=.01,count=10),dict(le='+Inf',count=10)],10),
            ([dict(le=.01,count=5),dict(le=.02,count=10)],10),
            ([],10)]:
            with self.assertRaises(ValueError):histogram_quantiles(buckets,count)

    def test_tail_in_infinite_bucket_is_unbounded(self):
        result=histogram_quantiles([dict(le=.01,count=9),dict(le='+Inf',count=10)],10)
        self.assertIsNone(result['p99_estimate_ms'])
        self.assertTrue(result['p99_unbounded_tail'])
        self.assertEqual(result['p99_bucket_lower_ms'],10.)

    def test_baseline_without_events_is_undefined(self):
        result=histogram_quantiles([],0)
        self.assertIsNone(result['p95_estimate_ms'])
        self.assertIsNone(result['p99_estimate_ms'])


if __name__ == '__main__':
    unittest.main()
