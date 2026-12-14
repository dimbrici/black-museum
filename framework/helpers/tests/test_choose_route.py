import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from pkgtest import BASE_PKG, HELPERS_DIR, make_repo, run_script, write, write_package

sys.path.insert(0, HELPERS_DIR)
import choose_route

SMALL = {"implementation": {"size": "small"}}
LARGE = {"implementation": {"size": "large"}}


def pkg(risk="LOW", **extra):
    return dict(risk=risk, **extra)


class ChooseTest(unittest.TestCase):
    def test_high(self):
        self.assertEqual(choose_route.choose(pkg("HIGH"), {}), ("high-risk", "risk tier HIGH"))

    def test_plan_is_high(self):
        self.assertEqual(
            choose_route.choose(pkg("LOW", plan="p.md"), {}),
            ("high-risk", "one of several packages in plan p.md"),
        )

    def test_high_beats_plan(self):
        self.assertEqual(choose_route.choose(pkg("HIGH", plan="p.md"), {})[1], "risk tier HIGH")

    def test_medium_needs_no_size(self):
        self.assertEqual(choose_route.choose(pkg("MEDIUM"), {}), ("medium-risk", "risk tier MEDIUM"))

    def test_plan_beats_medium(self):
        self.assertEqual(choose_route.choose(pkg("MEDIUM", plan="p.md"), {})[0], "high-risk")

    def test_low_small(self):
        self.assertEqual(
            choose_route.choose(pkg(), SMALL),
            ("medium-risk", "LOW work on a small implementation model"),
        )

    def test_low_large(self):
        self.assertEqual(
            choose_route.choose(pkg(), LARGE),
            ("low-risk", "risk tier LOW on a large implementation model"),
        )

    def test_size_missing_or_bad(self):
        for models in ({}, {"implementation": {}}, {"implementation": {"size": "huge"}}, {"implementation": "x"}):
            with self.assertRaises(choose_route.RouteError) as ctx:
                choose_route.choose(pkg(), models)
            self.assertEqual(
                str(ctx.exception),
                "models.yaml: the implementation route needs size: small or size: large",
            )

    def test_package_raises(self):
        route, reason = choose_route.choose(pkg(route="high-risk"), LARGE)
        self.assertEqual(route, "high-risk")
        self.assertEqual(
            reason, "raised by the package (computed low-risk: risk tier LOW on a large implementation model)"
        )

    def test_package_equal_keeps_reason(self):
        self.assertEqual(choose_route.choose(pkg("MEDIUM", route="medium-risk"), {}), ("medium-risk", "risk tier MEDIUM"))

    def test_package_lower_refused(self):
        with self.assertRaises(choose_route.RouteError) as ctx:
            choose_route.choose(pkg("HIGH", route="low-risk"), {})
        self.assertEqual(
            str(ctx.exception),
            "package route low-risk is below the computed high-risk (risk tier HIGH); a route can only be raised",
        )

    def test_load_models(self):
        with tempfile.TemporaryDirectory() as t:
            path = os.path.join(t, "m.yaml")
            write(path, "implementation:\n  size: small\n")
            self.assertEqual(choose_route.load_models(path), SMALL)
            write(path, "a: [unclosed\n")
            with self.assertRaises(choose_route.RouteError):
                choose_route.load_models(path)
            with self.assertRaises(choose_route.RouteError):
                choose_route.load_models(os.path.join(t, "none.yaml"))


class CliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = make_repo(self.tmp.name)
        self.models = os.path.join(self.tmp.name, "models.yaml")
        write(self.models, "implementation:\n  size: large\n")
        write_package(self.repo, "T1", text=BASE_PKG.format(id="T1", report="/srv/r.md"))

    def tearDown(self):
        self.tmp.cleanup()

    def test_prints_route(self):
        res = run_script("choose_route.py", self.models, self.repo, "T1")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(res.stdout.strip(), "low-risk (risk tier LOW on a large implementation model)")

    def test_problem_exit_2(self):
        write(self.models, "implementation: {}\n")
        res = run_script("choose_route.py", self.models, self.repo, "T1")
        self.assertEqual(res.returncode, 2)
        self.assertIn("choose_route: models.yaml: the implementation route needs size", res.stderr)

    def test_unknown_package_and_usage(self):
        self.assertEqual(run_script("choose_route.py", self.models, self.repo, "NOPE").returncode, 2)
        self.assertEqual(run_script("choose_route.py", self.models).returncode, 2)


if __name__ == "__main__":
    unittest.main()
