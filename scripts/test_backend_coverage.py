"""Exercise the backend gate with temporary Maven reports."""

import tempfile
import unittest
from collections import Counter
from pathlib import Path
from xml.etree.ElementTree import ParseError

from check_backend_coverage import INFORMATIONAL, LIMITS, check_tests, read_coverage, summary


def lines(covered, missed):
    return Counter({("LINE", "covered"): covered, ("LINE", "missed"): missed})


class CoverageTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.backend = Path(temp.name)
        self.totals = {module: lines(1, 10) for module in INFORMATIONAL}

    def write(self, path, content):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    def test_each_minimum_is_inclusive_and_independent(self):
        self.totals.update({name: lines(100, 0) for name in LIMITS})
        for name, minimum in LIMITS.items():
            with self.subTest(module=name):
                self.totals[name] = lines(minimum, 100 - minimum)
                self.assertTrue(summary(self.totals)[1])
                self.totals[name] = lines(minimum - 1, 101 - minimum)
                self.assertFalse(summary(self.totals)[1])
                self.totals[name] = lines(100, 0)

    def test_pending_module_requires_reports_as_soon_as_sources_exist(self):
        module = self.backend / "scholar-search"
        self.write(module / "src/main/resources/index.json", "{}")
        self.assertEqual(read_coverage(module), {})
        report, passed = summary(self.totals)
        self.assertTrue(passed)
        self.assertIn("| search | — | — | 80% | Pending implementation |", report)

        self.write(module / "src/main/java/org/scholarflow/search/Query.java", "class Query {}")
        site = module / "target/site/jacoco"
        self.write(site / "index.html", "<html/>")
        with self.assertRaises(FileNotFoundError):
            read_coverage(module)
        self.write(site / "jacoco.xml", "")
        with self.assertRaises(ParseError):
            read_coverage(module)
        self.write(site / "jacoco.xml", '<report name="scholar-search"><sessioninfo/></report>')
        with self.assertRaisesRegex(ValueError, "Query.java"):
            read_coverage(module)
        self.assertFalse(summary({**self.totals, "search": Counter()})[1])

    def test_processing_api_cannot_mask_uncovered_matching_code(self):
        module = self.backend / "scholar-processing"
        packages = []
        for part, covered in (("api", 100), ("cleaning/domain", 100), ("application/matching", 0)):
            package = f"org/scholarflow/processing/{part}"
            self.write(module / "src/main/java" / package / "Rule.java", "class Rule {}")
            packages.append(
                f'<package name="{package}"><sourcefile name="Rule.java">'
                f'<counter type="LINE" covered="{covered}" missed="{100-covered}"/>'
                '</sourcefile></package>'
            )
        site = module / "target/site/jacoco"
        self.write(site / "index.html", "<html/>")
        self.write(
            site / "jacoco.xml",
            '<report name="scholar-processing"><sessioninfo/>' + "".join(packages) + "</report>",
        )
        totals = read_coverage(module)
        self.assertEqual(totals["processing"], lines(100, 0))
        self.assertEqual(totals["processing.cleaning"], lines(100, 0))
        self.assertEqual(totals["processing.matching"], lines(0, 100))
        self.assertFalse(summary({**self.totals, **totals})[1])

    def test_new_module_cannot_skip_its_test_phase(self):
        module = self.backend / "scholar-auth"
        self.assertEqual(check_tests(module), 0)
        self.write(module / "src/test/java/SessionTest.java", "class SessionTest {}")
        with self.assertRaisesRegex(ValueError, "surefire"):
            check_tests(module)

    def test_missing_integration_run_skipped_tests_and_empty_execution_data_fail(self):
        module = self.backend / "scholar-web"
        target = module / "target"
        suite = '<testsuite tests="1" failures="0" errors="0" skipped="0"/>'
        self.write(target / "surefire-reports/TEST-ApiTest.xml", suite)
        with self.assertRaisesRegex(ValueError, "failsafe"):
            check_tests(module)
        integration = target / "failsafe-reports/TEST-TransactionIT.xml"
        self.write(integration, suite.replace('skipped="0"', 'skipped="1"'))
        with self.assertRaisesRegex(ValueError, "skipped"):
            check_tests(module)
        self.write(integration, suite)
        self.write(target / "jacoco.exec", "")
        with self.assertRaisesRegex(ValueError, "Empty"):
            check_tests(module)
        self.write(target / "jacoco.exec", "data")
        self.assertEqual(check_tests(module), 2)


if __name__ == "__main__":
    unittest.main()
