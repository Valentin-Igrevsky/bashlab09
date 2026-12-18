"""Check HTML safety and honest handling of incomplete or corrupt artifacts."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

spec = importlib.util.spec_from_file_location('merge', Path(__file__).resolve().parents[1] / 'pipeline/merge_reports.py')
merge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(merge)


class ReportTests(unittest.TestCase):
    def test_scanner_text_is_escaped(self):
        data = {'scans': [{'source': 'Trivy', 'status': 'PRESENT', 'count': 1}], 'findings': [dict(source='Trivy', id='CVE-demo', severity='HIGH', target='<script>alert(1)</script>', title='<img src=x onerror=alert(1)>', description='unsafe & text', fix='', score='', origin='')]}
        rendered = merge.render(data)
        self.assertNotIn('<script>', rendered)
        self.assertNotIn('<img src=x', rendered)
        self.assertIn('&lt;script&gt;', rendered)
        self.assertIn('unsafe &amp; text', rendered)

    def test_absent_reports_are_missing(self):
        with tempfile.TemporaryDirectory() as scratch:
            report = merge.merge(Path(scratch))
        self.assertEqual(len(report['scans']), 5)
        self.assertTrue(all(item['status'] == 'MISSING' and item['count'] is None for item in report['scans']))
        self.assertIn('Report missing', merge.render(report))

    def test_corrupt_json_is_not_a_clean_scan(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            (root/'trivy-report.json').write_text('not json')
            with self.assertRaises(json.JSONDecodeError):
                merge.merge(root)


if __name__ == '__main__':
    unittest.main(verbosity=2)
