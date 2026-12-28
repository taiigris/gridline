import argparse
import unittest
from pathlib import Path

from update_tracks import build_steps


def make_args(quelle=None, dry_run=False, neu_leeren=False) -> argparse.Namespace:
    return argparse.Namespace(quelle=quelle, dry_run=dry_run, neu_leeren=neu_leeren)


class BuildStepsHotCueTests(unittest.TestCase):
    def test_last_step_sets_hot_cues_including_last_drop(self):
        _, command = build_steps(make_args(quelle=Path("/tmp/neu")))[-1]
        self.assertEqual(command, ["auto_hot_cues.py", "--last-drop-ergaenzen"])

    def test_hot_cues_run_after_analysis_check(self):
        scripts = [command[0] for _, command in build_steps(make_args())]
        self.assertLess(scripts.index("check_analysis.py"), scripts.index("auto_hot_cues.py"))

    def test_hot_cue_step_only_touches_new_songs(self):
        _, command = build_steps(make_args())[-1]
        self.assertNotIn("--bestehende", command)

    def test_dry_run_is_passed_to_hot_cue_step(self):
        _, command = build_steps(make_args(dry_run=True))[-1]
        self.assertEqual(command, ["auto_hot_cues.py", "--dry-run", "--last-drop-ergaenzen"])


class BuildStepsBeatgridTests(unittest.TestCase):
    def test_beatgrid_is_fixed_after_analysis_check_and_before_hot_cues(self):
        scripts = [command[0] for _, command in build_steps(make_args())]
        self.assertLess(scripts.index("check_analysis.py"), scripts.index("fix_beatgrid.py"))
        self.assertLess(scripts.index("fix_beatgrid.py"), scripts.index("auto_hot_cues.py"))

    def test_dry_run_is_passed_to_beatgrid_step(self):
        commands = [command for _, command in build_steps(make_args(dry_run=True))]
        self.assertIn(["fix_beatgrid.py", "--dry-run"], commands)


class BuildStepsExportCheckTests(unittest.TestCase):
    def test_export_check_runs_after_repair_and_before_sorting(self):
        scripts = [command[0] for _, command in build_steps(make_args())]
        self.assertLess(scripts.index("fix_export_files.py"), scripts.index("check_export.py"))
        self.assertLess(scripts.index("check_export.py"), scripts.index("sort_by_profile.py"))

    def test_dry_run_is_passed_to_export_check(self):
        commands = [command for _, command in build_steps(make_args(dry_run=True))]
        self.assertIn(["check_export.py", "--dry-run"], commands)


if __name__ == "__main__":
    unittest.main()
