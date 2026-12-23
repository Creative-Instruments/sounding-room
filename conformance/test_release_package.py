from __future__ import annotations

import hashlib
import importlib.util
from importlib.metadata import PackageNotFoundError, version
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import tomllib
import unittest
import zipfile

from soundingroom import __version__
from soundingroom.mcp_server import VERSION as MCP_VERSION

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / ".github" / "scripts" / "build_release_package.py"
SPEC = importlib.util.spec_from_file_location("build_release_package", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)

SKILL_FILES = {
    f"skills/{name}/SKILL.md"
    for name in (
        "ask-the-panel",
        "audience-ad-testing-lab",
        "audience-data-lab",
        "audience-panel-builder",
        "content-simulator",
        "crisis-simulator",
        "focus-group-moderator",
        "real-world-outcome-data-prep",
        "soundingroom-help",
        "soundingroom-mode",
    )
}


class ReleasePackageTests(unittest.TestCase):
    def test_standalone_wheel_matches_sealed_release(self) -> None:
        try:
            setuptools_major = int(version("setuptools").split(".")[0])
            version("wheel")
        except PackageNotFoundError:
            self.skipTest("Wheel parity requires setuptools>=77 and wheel in the test environment.")
        if setuptools_major < 77:
            self.skipTest("Wheel parity requires setuptools>=77 in the test environment.")

        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        source = root / "source"
        release_zip = MODULE.build_archive(ROOT, root)
        with zipfile.ZipFile(release_zip) as archive:
            archive.extractall(source)
        manifest_path = MODULE.MANIFEST_PATH.as_posix()
        manifest_bytes = (source / manifest_path).read_bytes()
        manifest = json.loads(manifest_bytes)
        expected = sorted({*manifest["files"], "README.md", manifest_path})
        env = {key: value for key, value in os.environ.items()
               if key not in {"SOUNDINGROOM_ROOT", "PYTHONPATH", "PYTHONHOME"}}
        env["PYTHONDONTWRITEBYTECODE"] = "1"

        def run(*command, cwd=root):
            result = subprocess.run(command, cwd=cwd, env=env, capture_output=True, text=True, timeout=120)
            self.assertEqual(0, result.returncode, result.stdout + result.stderr)
            return result.stdout

        run(sys.executable, "-m", "pip", "wheel", "--no-build-isolation", "--no-deps",
            "--wheel-dir", str(root), ".", cwd=source)
        wheel, = root.glob("*.whl")
        prefix = "soundingroom/_bundle/"
        with zipfile.ZipFile(wheel) as archive:
            members = sorted(name.removeprefix(prefix) for name in archive.namelist()
                             if name.startswith(prefix) and not name.endswith("/"))
            self.assertEqual(expected, members)
            self.assertEqual(manifest_bytes, archive.read(prefix + manifest_path))

        venv = root / "venv"
        run(sys.executable, "-m", "venv", str(venv))
        python = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        run(python, "-m", "pip", "install", "--no-index", "--no-deps", "--no-compile", str(wheel))
        bundle = Path(run(python, "-I", "-c",
                          "from soundingroom.registry import resolve_repo_root; print(resolve_repo_root())").strip())
        self.assertTrue(bundle.is_relative_to(venv))
        self.assertEqual(expected, sorted(file.relative_to(bundle).as_posix()
                                          for file in bundle.rglob("*") if file.is_file()))
        installed = json.loads(run(python, bundle / "conformance/ci_fast_validation.py", "verify-release-identity"))
        self.assertEqual("2.3.1", installed["release_version"])
        self.assertEqual(manifest["release_tree_sha256"], installed["release_tree_sha256"])

    def test_archive_is_deterministic_complete_and_uploadable(self) -> None:
        with tempfile.TemporaryDirectory() as first, tempfile.TemporaryDirectory() as second:
            archive_one = MODULE.build_archive(ROOT, Path(first))
            archive_two = MODULE.build_archive(ROOT, Path(second))
            self.assertEqual(archive_one.name, "sounding-room-plugin.zip")
            self.assertLess(archive_one.stat().st_size, MODULE.MAX_CLAUDE_UPLOAD_BYTES)
            self.assertEqual(
                hashlib.sha256(archive_one.read_bytes()).digest(),
                hashlib.sha256(archive_two.read_bytes()).digest(),
            )

            manifest = json.loads((ROOT / MODULE.MANIFEST_PATH).read_text(encoding="utf-8"))
            self.assertEqual("2.3.1", manifest["release_version"])
            project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
            self.assertEqual(manifest["release_version"], project["version"])
            self.assertEqual(manifest["release_version"], __version__)
            self.assertEqual(manifest["release_version"], MCP_VERSION)
            expected = sorted({*manifest["files"], "README.md", MODULE.MANIFEST_PATH.as_posix()})
            extracted = Path(second) / "extracted"
            with zipfile.ZipFile(archive_one) as archive:
                self.assertEqual(expected, archive.namelist())
                self.assertIsNone(archive.testzip())
                self.assertIn(".claude-plugin/plugin.json", archive.namelist())
                self.assertIn(".codex-plugin/plugin.json", archive.namelist())
                for upgrade_file in (
                    "agents/soundingroom-agent.md",
                    "pyproject.toml",
                    "soundingroom/cli.py",
                    "soundingroom/install.py",
                    "soundingroom/mcp_server.py",
                    "skills/soundingroom_chrome.py",
                    "docs/guides/agency-platform-deployment.md",
                    "docs/examples/mcp-client-configs.json",
                    "skills/soundingroom-mode/scripts/soundingroom_session.py",
                    "skills/soundingroom-mode/playbooks/moderated-focus-group.md",
                    "skills/focus-group-moderator/scripts/render_focus_group_html.py",
                    "skills/audience-panel-builder/scripts/prepare_transcript_voicebank.py",
                    "skills/audience-panel-builder/scripts/rake_consumer_panel.py",
                    "skills/content-simulator/scripts/ssr_scorer.py",
                    "skills/content-simulator/scripts/run_content_saliency.py",
                ):
                    self.assertIn(upgrade_file, archive.namelist())
                self.assertEqual(
                    SKILL_FILES,
                    {name for name in manifest["files"] if name.startswith("skills/") and name.endswith("/SKILL.md")},
                )
                archive.extractall(extracted)

            outcome_scripts = MODULE.MANIFEST_PATH.parent.parent / "scripts"
            result = subprocess.run(
                [
                    sys.executable,
                    "-c",
                    "import sys; sys.path.insert(0, sys.argv[1]); "
                    "from outcome_data_prep.runtime_guard import require_approved_runtime; "
                    "print(require_approved_runtime('validate_study').release_tree_sha256)",
                    str(extracted / outcome_scripts),
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(0, result.returncode, result.stderr)
            self.assertEqual(manifest["release_tree_sha256"], result.stdout.strip())


if __name__ == "__main__":
    unittest.main()
