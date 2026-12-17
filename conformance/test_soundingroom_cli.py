"""Offline conformance for the unified CLI and API worker runner."""

from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timezone
import io
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Barrier
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from soundingroom import __version__
from soundingroom.cli import main
from soundingroom.doctor import API_KEYS, _probe_modules, diagnose, format_report, venv_python
from soundingroom.install import AGENT, SKILL_DESTINATIONS
from soundingroom.registry import GROUPS, SKILLS, list_skills, plugin_root
from soundingroom.runner import RunnerError, _NoRedirects, run_workers
from soundingroom.setup_extras import setup

ROOT = Path(__file__).resolve().parents[1]
MOCK_KEY = "fictional-test-key-N7M8P9"
MAC_HOME = "/" + "Users" + "/"
WIN_HOME = "C:" + "\\" + "Users" + "\\"


class EnvironmentTests(unittest.TestCase):
    def test_registry_lists_all_skills_and_verified_routes(self):
        entries = list_skills(ROOT)
        self.assertEqual(len(entries), 10)
        self.assertEqual({entry["slug"] for entry in entries}, {skill.slug for skill in SKILLS})
        self.assertEqual(len(GROUPS), 9)
        for entry in entries:
            self.assertEqual(entry["name"], entry["slug"])
            self.assertTrue(entry["description"].strip())
            self.assertFalse(entry["description"].startswith('"'))
            for script in entry["subcommands"].values():
                self.assertTrue((ROOT / script).is_file(), script)
        with self.assertRaises(TypeError):
            GROUPS["simulate"].commands["plan"] = None

    @patch("soundingroom.doctor._probe_modules", return_value={})
    def test_doctor_optional_failures_and_credential_privacy(self, _probe):
        keys = {name: MOCK_KEY + name for name in API_KEYS[:-1]}
        with patch.dict(os.environ, keys | {"APIFY_TOKEN": ""}, clear=True):
            report = diagnose()
        self.assertTrue(report["ready"])
        self.assertEqual(report["core"]["missing"], [])
        self.assertEqual(report["api_keys"]["OPENAI_API_KEY"], {"configured": True})
        self.assertEqual(report["api_keys"]["GOOGLE_API_KEY"], {"configured": True})
        self.assertEqual(report["api_keys"]["APIFY_TOKEN"], {"configured": False})
        self.assertNotIn(MOCK_KEY, json.dumps(report) + format_report(report))
        for name, module in report["optional"].items():
            self.assertFalse(module["installed"])
            self.assertIn(f"soundingroom setup --with {name}", format_report(report))

    @patch("soundingroom.doctor._probe_modules", return_value={})
    def test_root_override_and_incomplete_environment(self, _probe):
        with TemporaryDirectory() as directory, patch.dict(os.environ, {"SOUNDINGROOM_ROOT": directory}):
            with self.assertRaisesRegex(ValueError, "must contain a skills/ directory"):
                plugin_root()
            root = Path(directory).resolve()
            (root / "skills").mkdir()
            self.assertEqual(plugin_root(), root)
            with patch("soundingroom.doctor.sys.version_info", (3, 10, 9)):
                report = diagnose()
        self.assertFalse(report["ready"])
        self.assertIn("agents/soundingroom-agent.md", report["core"]["missing"])
        self.assertIn("skills/soundingroom-help/SKILL.md", report["core"]["missing"])
        self.assertIn("requires 3.11", format_report(report))

    def test_doctor_checks_target_venv_and_sum_repository(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            target = root / "env"
            target.mkdir()
            (target / "pyvenv.cfg").touch()
            repo = root / "SUM"
            repo.mkdir()
            (repo / "inference.py").touch()
            with patch("soundingroom.doctor._probe_modules", return_value={"torch": True}) as probe:
                for env in ({"SOUNDINGROOM_SUM_REPO": str(repo)}, {"SUM_REPO": str(repo)},
                            {"SOUNDINGROOM_SUM_REPO": str(repo), "SUM_REPO": str(root / "missing")}):
                    with self.subTest(env=env), patch.dict(os.environ, env, clear=True):
                        report = diagnose(venv=target)
                        self.assertTrue(report["optional"]["sum"]["installed"])
                with patch.dict(os.environ, {"SOUNDINGROOM_SUM_REPO": str(root / "missing")}):
                    report = diagnose(venv=target, sum_repo=repo)
                self.assertEqual(len(probe.call_args_list), 4)
                probe.assert_called_with(venv_python(target))
        self.assertTrue(report["optional"]["sum"]["installed"])
        self.assertFalse(report["optional"]["sum"]["checkpoint_present"])
        self.assertIn("checkpoint missing", format_report(report))

    def test_module_entrypoint_doctor_json(self):
        result = subprocess.run([sys.executable, "-m", "soundingroom", "doctor", "--json"],
                                cwd=ROOT, check=True, text=True, capture_output=True)
        self.assertTrue(json.loads(result.stdout)["ready"])

    def test_doctor_isolates_slow_imports_and_scrubs_probe_environment(self):
        def execute(command, **kwargs):
            modules = command[4:]
            self.assertNotIn("GOOGLE_API_KEY", kwargs["env"])
            if "torch" in modules or "sentence_transformers" in modules:
                raise subprocess.TimeoutExpired(command, kwargs["timeout"])
            return SimpleNamespace(stdout=json.dumps(dict.fromkeys(modules, True)))

        with (patch.dict(os.environ, {"GOOGLE_API_KEY": MOCK_KEY}),
              patch("soundingroom.doctor.subprocess.run", side_effect=execute) as probe):
            observed = _probe_modules(Path(sys.executable))
        self.assertEqual(observed, {"duckdb": True, "concordia": True, "openpyxl": True})
        self.assertEqual(probe.call_count, 3)

    @patch("soundingroom.setup_extras.subprocess.run")
    def test_setup_orders_commands_and_has_no_dry_run_side_effects(self, execute):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            report = setup(["sum,ssr,duckdb", "duckdb", "excel"], venv=root / "env",
                           sum_dir=root / "model/SUM", dry_run=True)
            self.assertEqual(list(root.iterdir()), [])
            self.assertEqual(report["modules"], ["sum", "ssr", "duckdb", "excel"])
            create, probe, clone, checkout, install = report["commands"]
            self.assertEqual(create[2:4], ["-m", "venv"])
            self.assertEqual(probe[0], str(venv_python(Path(report["venv"]))))
            self.assertEqual(clone[:3], ["git", "clone", "--"])
            self.assertEqual(checkout[:3], ["git", "-C", clone[-1]])
            self.assertEqual(checkout[-1], "03b6eb88f35a71e9106e895014bdd8ff526d947e")
            self.assertEqual(install[:6], [probe[0], "-I", "-m", "pip", "--isolated", "install"])
            self.assertEqual(install.count("duckdb>=1.1"), 1)
            self.assertIn("torchvision", install)
            self.assertIn("sum_model.pth", "\n".join(report["notes"]))
            self.assertIn("--sum-repo", report["verification_command"])
        execute.assert_not_called()

    def test_defaults_and_invalid_setup_targets(self):
        with TemporaryDirectory() as directory, patch.dict(os.environ, {"HOME": directory}):
            root = Path(directory).resolve()
            with patch("soundingroom.setup_extras.sys.version_info", (3, 12)):
                report = setup(["all"], dry_run=True)
            self.assertEqual(Path(report["venv"]), root / ".soundingroom/venv")
            self.assertEqual(report["modules"], ["sum", "ssr", "duckdb", "concordia", "excel"])
            with self.assertRaisesRegex(ValueError, "already exists"):
                setup(["duckdb"], venv=root, dry_run=True)
            with self.assertRaisesRegex(ValueError, "separate"):
                setup(["sum"], venv=root / "venv", sum_dir=root / "venv/SUM", dry_run=True)
            (root / "SUM").mkdir()
            with self.assertRaisesRegex(ValueError, "inference.py"):
                setup(["sum"], venv=root / "venv", sum_dir=root / "SUM", dry_run=True)
        with self.assertRaisesRegex(ValueError, "optional modules"):
            setup(["duckdb,any-package"], dry_run=True)
        with self.assertRaisesRegex(ValueError, "outside"):
            setup(["duckdb"], venv=ROOT, dry_run=True)
        with self.assertRaisesRegex(ValueError, "outside"):
            setup(["duckdb"], venv=ROOT / "power-venv", dry_run=True)
        with TemporaryDirectory() as directory, self.assertRaisesRegex(ValueError, "outside"):
            setup(["sum"], venv=Path(directory) / "venv", sum_dir=ROOT / "SUM", dry_run=True)
        with TemporaryDirectory() as directory, patch("soundingroom.setup_extras.sys.version_info", (3, 11)):
            with self.assertRaisesRegex(ValueError, "Python 3.12"):
                setup(["concordia"], venv=Path(directory) / "venv", dry_run=True)

    def test_install_verifies_the_venv_before_pip_and_runs_doctor(self):
        with TemporaryDirectory() as directory:
            target = Path(directory).resolve()
            (target / "pyvenv.cfg").touch()
            python = venv_python(target)
            python.parent.mkdir()
            python.touch()
            health = {"ready": True, "optional": {"duckdb": {"installed": True}}}
            with (patch("soundingroom.setup_extras.subprocess.run") as execute,
                  patch("soundingroom.setup_extras.diagnose", return_value=health) as doctor):
                execute.return_value = SimpleNamespace(returncode=0, stdout=f"{target}\n")
                self.assertTrue(setup(["duckdb"], venv=target)["ready"])
                probe, install = execute.call_args_list
                self.assertEqual(probe.args[0][0], str(python))
                self.assertEqual(install.args[0][-1], "duckdb>=1.1")
                self.assertIs(install.kwargs["shell"], False)
                doctor.assert_called_once_with(venv=target, sum_repo=None)

                execute.reset_mock()
                doctor.reset_mock()
                execute.return_value.stdout = str(target.parent)
                with self.assertRaisesRegex(ValueError, "does not run inside"):
                    setup(["duckdb"], venv=target)
                self.assertEqual(execute.call_count, 1)
                doctor.assert_not_called()

                execute.reset_mock()
                execute.return_value = SimpleNamespace(returncode=3, stdout=str(target))
                with self.assertRaisesRegex(ValueError, "Concordia requires Python 3.12"):
                    setup(["concordia"], venv=target)
                self.assertEqual(execute.call_count, 1)
                doctor.assert_not_called()


    def test_sum_clone_publishes_a_complete_checkout_and_cleans_failures(self):
        for clone_result in ("failed", "incomplete", "complete"):
            with self.subTest(clone_result=clone_result), TemporaryDirectory() as directory:
                root = Path(directory).resolve()
                target = root / "env"
                checkout = root / "models" / "SUM"
                python = venv_python(target)
                python.parent.mkdir(parents=True)
                python.touch()
                (target / "pyvenv.cfg").touch()

                def execute(command, **kwargs):
                    self.assertNotIn("GOOGLE_API_KEY", kwargs["env"])
                    if command[:2] != ["git", "clone"]:
                        return SimpleNamespace(returncode=0, stdout=str(target))
                    staged = Path(command[-1])
                    self.assertTrue(staged.is_relative_to(checkout.parent))
                    self.assertFalse(checkout.exists())
                    staged.mkdir()
                    if clone_result == "complete":
                        (staged / "inference.py").touch()
                    return SimpleNamespace(returncode=1 if clone_result == "failed" else 0)

                health = {"ready": True, "optional": {"sum": {"installed": True}}}
                with (patch.dict(os.environ, {"GOOGLE_API_KEY": MOCK_KEY}),
                      patch("soundingroom.setup_extras.subprocess.run", side_effect=execute),
                      patch("soundingroom.setup_extras.diagnose", return_value=health)):
                    if clone_result == "complete":
                        self.assertTrue(setup(["sum"], venv=target, sum_dir=checkout)["ready"])
                        self.assertTrue((checkout / "inference.py").is_file())
                        self.assertEqual(list(checkout.parent.iterdir()), [checkout])
                    else:
                        with self.assertRaisesRegex(ValueError, "Git clone failed|no inference.py"):
                            setup(["sum"], venv=target, sum_dir=checkout)
                        self.assertEqual(list(checkout.parent.iterdir()), [])


class RoutingTests(unittest.TestCase):
    def test_passthrough_preserves_order_and_return_code(self):
        with patch("soundingroom.cli.subprocess.run", return_value=SimpleNamespace(returncode=17)) as execute:
            code = main(["simulate", "plan", "--help", "--arg", "words with spaces"])
        self.assertEqual(code, 17)
        execute.assert_called_once_with(
            [sys.executable, str(ROOT / "skills/content-simulator/scripts/plan_simulation.py"),
             "--help", "--arg", "words with spaces"], shell=False,
        )

    def test_embedded_subcommands_and_list(self):
        for args, command in [(["focus-group", "packet"], "packet"), (["crisis", "plan"], "init"),
                              (["mode", "status"], "status")]:
            with self.subTest(group=args[0]), patch("soundingroom.cli.subprocess.run") as execute:
                execute.return_value.returncode = 0
                self.assertEqual(main([*args, "--help"]), 0)
                self.assertEqual(execute.call_args.args[0][-2:], [command, "--help"])
        output = io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(main(["panel", "--list"]), 0)
        self.assertIn("voicebank-scrub", output.getvalue())
        self.assertIn("skills/audience-panel-builder/scripts/prepare_transcript_voicebank.py", output.getvalue())

    def test_version_and_mcp_forwarding(self):
        output = io.StringIO()
        with redirect_stdout(output), self.assertRaises(SystemExit) as stopped:
            main(["--version"])
        self.assertEqual(stopped.exception.code, 0)
        self.assertEqual(output.getvalue().strip(), __version__)
        with patch.dict(sys.modules, {"soundingroom.mcp_server": SimpleNamespace(main=lambda args: len(args))}):
            self.assertEqual(main(["mcp", "--arg", "value"]), 2)
        error = io.StringIO()
        with patch.dict(sys.modules, {"soundingroom.mcp_server": None}), redirect_stderr(error):
            self.assertEqual(main(["mcp"]), 1)
        self.assertIn("MCP server is missing", error.getvalue())

    def test_runner_parser_never_echoes_unknown_secret_arguments(self):
        error = io.StringIO()
        with redirect_stderr(error), self.assertRaises(SystemExit) as stopped:
            main(["run-workers", "--api-key", MOCK_KEY])
        self.assertEqual(stopped.exception.code, 2)
        self.assertNotIn(MOCK_KEY, error.getvalue())


def provider_answer(provider, answer):
    if provider == "anthropic":
        response = {"content": [{"type": "text", "text": answer}], "stop_reason": "end_turn"}
    elif provider == "openai":
        response = {"choices": [{"message": {"content": answer}, "finish_reason": "stop"}]}
    else:
        response = {"candidates": [{"content": {"parts": [{"text": answer}]}, "finishReason": "STOP"}]}
    return json.dumps(response).encode()


def request_job(request, provider):
    data = json.loads(request.data)
    if provider == "gemini":
        contents, = data["contents"]
        assert contents["role"] == "user"
        return json.loads(contents["parts"][0]["text"])
    messages = list(data["messages"])
    if provider == "openai":
        assert messages.pop(0)["role"] == "system"
    message, = messages
    assert message["role"] == "user"
    return json.loads(message["content"])


class InstallTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.project = self.root / "project"
        self.home = self.root / "home"
        self.home.mkdir()
        self.enterContext(patch.dict(os.environ, {"HOME": str(self.home), "USERPROFILE": str(self.home),
                                                 "SOUNDINGROOM_ROOT": str(ROOT)}))

    def run_install(self, *options, expected=0):
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = main(["install", "--json", *map(str, options)])
        self.assertEqual(code, expected, stdout.getvalue() + stderr.getvalue())
        return json.loads(stdout.getvalue())

    def assert_skills(self, base, target):
        installed = base / SKILL_DESTINATIONS[target]
        self.assertEqual({path.name for path in installed.iterdir() if path.is_dir()}, {skill.slug for skill in SKILLS})
        for skill in SKILLS:
            path = Path(skill.slug, "SKILL.md")
            self.assertEqual((installed / path).read_bytes(), (ROOT / "skills" / path).read_bytes())
        for filename in ("soundingroom_chrome.py", "studio.css"):
            self.assertEqual((installed / filename).read_bytes(), (ROOT / "skills" / filename).read_bytes())

    def test_default_dry_run_lists_exact_files_without_writes(self):
        report = self.run_install("--project-dir", self.project, "--dry-run")
        self.assertEqual(report["targets"], ["claude", "codex", "gemini", "cursor"])
        self.assertTrue(report["dry_run"])
        self.assertEqual(list(self.root.iterdir()), [self.home])
        self.assertEqual(list(self.home.iterdir()), [])
        applied = self.run_install("--project-dir", self.project)
        self.assertEqual(report["files"], applied["files"])
        self.assertEqual(report["mcp"], applied["mcp"])
        self.assertEqual(set(map(Path, report["files"])),
                         {path for path in self.project.rglob("*") if path.is_file()})

    def test_claude_project_install_copies_skills_and_agent(self):
        self.run_install("--target", "claude", "--scope", "project", "--project-dir", self.project)
        self.assert_skills(self.project, "claude")
        self.assertEqual((self.project / ".claude" / AGENT).read_bytes(), (ROOT / AGENT).read_bytes())
        renderer = self.project / ".claude/skills/focus-group-moderator/scripts/render_focus_group_html.py"
        result = subprocess.run([sys.executable, "-E", "-s", renderer, "--help"], cwd=self.project,
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_cursor_merge_keeps_other_servers_and_launches_offline(self):
        config = self.project / ".cursor/mcp.json"
        config.parent.mkdir(parents=True)
        original = {"setting": True, "mcpServers": {"other": {"command": "other"},
                                                   "soundingroom": {"args": ["--allow-network-llm"]}}}
        config.write_text(json.dumps(original), encoding="utf-8")
        result = self.run_install("--target", "cursor", "--project-dir", self.project, expected=1)
        self.assertIn("Use --force to replace", result["error"])
        self.assertEqual(json.loads(config.read_bytes()), original)
        self.assertFalse((config.parent / "skills").exists())
        report = self.run_install("--target", "cursor", "--project-dir", self.project, "--force")
        self.assertEqual(report, self.run_install("--target", "cursor", "--project-dir", self.project))
        self.assert_skills(self.project, "cursor")
        updated = json.loads(config.read_bytes())
        self.assertEqual(updated["setting"], original["setting"])
        self.assertEqual(updated["mcpServers"]["other"], original["mcpServers"]["other"])
        entry = updated["mcpServers"]["soundingroom"]
        self.assertEqual(report["mcp"][str(config)], {"mcpServers": {"soundingroom": entry}})
        self.assertNotIn("--allow-network-llm", entry["args"])
        self.assertEqual(entry["args"][-2:], ["--workspace-root", str(self.project)])
        process = subprocess.run([entry["command"], *entry["args"], "--list-tools"], cwd=self.home,
                                 env={**os.environ, "SOUNDINGROOM_ALLOW_API_RUNNER": "1"},
                                 check=True, capture_output=True, timeout=30)
        self.assertEqual(len(json.loads(process.stdout)), 19)

    def test_malformed_config_leaves_all_targets_untouched_even_with_force(self):
        config = self.project / ".cursor/mcp.json"
        config.parent.mkdir(parents=True)
        for raw in (b"{bad", b"[]", b'{"mcpServers": []}', b'{"mcpServers": {}, "mcpServers": {}}'):
            with self.subTest(raw=raw):
                config.write_bytes(raw)
                result = self.run_install("--project-dir", self.project, "--force", expected=1)
                self.assertIn("Malformed MCP configuration", result["error"])
                self.assertEqual(config.read_bytes(), raw)
                self.assertEqual(set(self.project.rglob("*")), {config.parent, config})

    def test_codex_and_gemini_project_and_user_scopes(self):
        for target in ("codex", "gemini"):
            with self.subTest(target=target):
                self.run_install("--target", target, "--project-dir", self.project)
                self.assert_skills(self.project, target)
                self.run_install("--target", target, "--scope", "user")
                self.assert_skills(self.home, target)

    def test_desktop_and_user_cursor_require_explicit_workspace(self):
        self.project.mkdir()
        self.enterContext(patch("soundingroom.install.sys.platform", "darwin"))
        self.enterContext(patch("soundingroom.install.Path.cwd", return_value=self.root))
        config = self.home / "Library/Application Support/Claude/claude_desktop_config.json"
        for opts in (("--target", "claude-desktop"), ("--target", "cursor", "--scope", "user")):
            result = self.run_install(*opts, "--dry-run", expected=1)
            self.assertIn("require --workspace-root", result["error"])
        report = self.run_install("--target", "claude-desktop", "--workspace-root", self.root, "--dry-run")
        self.assertEqual(report["files"], [str(config)])
        entry = report["mcp"][str(config)]["mcpServers"]["soundingroom"]
        self.assertEqual(entry["args"][-2:], ["--workspace-root", str(self.root)])
        self.assertEqual(list(self.home.iterdir()), [])
        config.parent.mkdir(parents=True)
        original = {"mcpServers": {"local": {"command": "local"}}}
        config.write_text(json.dumps(original), encoding="utf-8")
        self.run_install("--target", "claude-desktop", "--workspace-root", self.project)
        updated = json.loads(config.read_bytes())
        self.assertEqual(updated["mcpServers"]["local"], original["mcpServers"]["local"])
        entry = updated["mcpServers"]["soundingroom"]
        self.assertEqual(entry["args"][-2:], ["--workspace-root", str(self.project)])
        self.assertNotIn("--allow-network-llm", entry["args"])

    def test_conflicting_skill_requires_force_and_unrelated_data_stays(self):
        directory = self.project / ".agents/skills/ask-the-panel"
        directory.mkdir(parents=True)
        unrelated = directory / "local-notes.md"
        unrelated.write_text("My notes", encoding="utf-8")
        metadata = directory / "SKILL.md"
        metadata.write_text("---\nname: custom\n---\n", encoding="utf-8")
        sibling = directory.parent / "another-skill"
        sibling.mkdir()
        for preview in ((), ("--dry-run",)):
            result = self.run_install("--target", "codex", "--project-dir", self.project, *preview, expected=1)
            self.assertIn("Use --force", result["error"])
            self.assertEqual(set(directory.parent.iterdir()), {sibling, directory})
            self.assertIn("name: custom", metadata.read_text(encoding="utf-8"))
        self.run_install("--target", "codex", "--project-dir", self.project, "--force")
        self.assertEqual(unrelated.read_text(encoding="utf-8"), "My notes")
        self.assertTrue(sibling.is_dir())
        metadata.write_text("---\nname: ask-the-panel\n---\nOlder version\n", encoding="utf-8")
        self.run_install("--target", "codex", "--project-dir", self.project)
        self.assertEqual(metadata.read_bytes(), (ROOT / "skills/ask-the-panel/SKILL.md").read_bytes())

    def test_source_directory_traversal_and_nul_are_refused(self):
        for option, value in (("--project-dir", ROOT), ("--project-dir", ROOT / "skills"),
                              ("--project-dir", self.project / "../escape"), ("--project-dir", "bad\0path"),
                              ("--workspace-root", self.home / "../escape"), ("--workspace-root", "bad\0path")):
            with self.subTest(option=option, value=value):
                self.run_install("--target", "claude", option, value, expected=1)
                self.assertFalse(self.project.exists())

    def test_directory_and_config_symlinks_are_refused_even_with_force(self):
        self.project.mkdir()
        (self.project / ".claude").symlink_to(self.home, target_is_directory=True)
        result = self.run_install("--target", "claude", "--project-dir", self.project, "--force", expected=1)
        self.assertIn(f"Symlinked directory is not supported for safety ({self.project / '.claude'})",
                      result["error"])
        self.assertIn("--project-dir", result["error"])
        self.assertEqual(list(self.home.iterdir()), [])
        (self.project / ".cursor").mkdir()
        (self.project / ".cursor/mcp.json").symlink_to(self.home / "missing.json")
        self.run_install("--target", "cursor", "--project-dir", self.project, "--force", expected=1)
        self.assertFalse((self.project / ".cursor/skills").exists())
        self.assertEqual(list(self.home.iterdir()), [])

    def test_mcp_install_warns_about_transient_uv_executable(self):
        for relative in ("uv/cache/env/bin/python", "uv/archive-v0/env/bin/python"):
            with self.subTest(relative=relative), patch("soundingroom.install.sys.executable", str(self.root / relative)):
                args = ("--target", "cursor", "--project-dir", str(self.project), "--dry-run")
                report = self.run_install(*args)
                warning, = report["warnings"]
                self.assertIn("transient uv cache", warning)
                self.assertIn("persistent Python environment", warning)
                stdout = io.StringIO()
                with redirect_stdout(stdout):
                    self.assertEqual(0, main(["install", *args]))
                self.assertIn(f"Warning: {warning}", stdout.getvalue())
                self.assertFalse(self.project.exists())


class RunnerTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.jobs = self.root / "jobs.json"
        self.prompt = self.root / "instructions.md"
        self.output = self.root / "responses.jsonl"
        self.prompt.write_text("Write a reaction to the fictional LampCo sample.", encoding="utf-8")
        self.jobs.write_text(json.dumps({"jobs": [{"job_id": "job-1", "content": "A new lamp."}]}))
        self.enterContext(patch.dict(os.environ, {}, clear=True))
        self.network = self.enterContext(patch("soundingroom.runner._https_transport"))
        self.addCleanup(self.network.assert_not_called)

    def dispatch(self, **options):
        defaults = {
            "jobs_path": self.jobs, "prompt_path": self.prompt, "output_path": self.output,
            "provider": "openai", "model": "model-1", "allow_network_llm": True,
        }
        return run_workers(**(defaults | options))

    def rows(self):
        return [json.loads(line) for line in self.output.read_text().splitlines()]

    def test_offline_refusal_precedes_io_and_dry_run_never_sends(self):
        with self.assertRaisesRegex(RunnerError, "offline by default"):
            self.dispatch(allow_network_llm=False, jobs_path=self.root / "missing.json")
        self.assertFalse(self.output.exists())
        os.environ["SOUNDINGROOM_ALLOW_API_RUNNER"] = "1"
        self.output.write_text("previous output\n")
        self.assertEqual(self.dispatch(dry_run=True)["job_count"], 1)
        self.assertEqual(self.output.read_text(), "previous output\n")

    def test_environment_opt_in_still_requires_provider_credential(self):
        os.environ["SOUNDINGROOM_ALLOW_API_RUNNER"] = "1"
        with self.assertRaisesRegex(RunnerError, "Configure OPENAI_API_KEY"):
            self.dispatch(allow_network_llm=False)
        os.environ["OPENAI_API_KEY"] = MOCK_KEY
        report = self.dispatch(allow_network_llm=False, transport=lambda *_: provider_answer("openai", "{}"))
        self.assertEqual(report["completed"], 1)

    def test_provider_endpoints_headers_and_fenced_json(self):
        providers = [
            ("anthropic", "https://api.anthropic.com/v1/messages", "X-api-key", MOCK_KEY),
            ("openai", "https://api.openai.com/v1/chat/completions", "Authorization", f"Bearer {MOCK_KEY}"),
            ("gemini", "https://generativelanguage.googleapis.com/v1beta/models/model-1:generateContent",
             "X-goog-api-key", MOCK_KEY),
        ]
        for provider, url, header, expected in providers:
            with self.subTest(provider=provider), patch.dict(os.environ, dict.fromkeys(API_KEYS, MOCK_KEY)):
                def transport(request, timeout):
                    self.assertEqual(request.full_url, url)
                    self.assertEqual(request.get_method(), "POST")
                    self.assertEqual(request.get_header(header), expected)
                    self.assertEqual(timeout, 5)
                    self.assertNotIn(MOCK_KEY, request.data.decode())
                    self.assertIn("LampCo", request.data.decode())
                    self.assertEqual(request_job(request, provider)["job_id"], "job-1")
                    return provider_answer(provider, "\x60\x60\x60json\n{\"reaction\":\"Practical\"}\n\x60\x60\x60")

                self.assertEqual(self.dispatch(provider=provider, transport=transport, timeout=5)["completed"], 1)
                row, = self.rows()
                self.assertEqual(row["reaction"], "Practical")
                self.assertEqual(row["job_id"], "job-1")
                self.assertEqual(datetime.fromisoformat(row["collected_at"]).tzinfo, timezone.utc)

    def test_rejects_model_injection_bad_limits_and_redirects(self):
        for options in ({"model": "../v1"}, {"model": "a?key=x"}, {"model": "x" * 129},
                        {"max_workers": 0}, {"timeout": float("inf")}, {"timeout": float("nan")}):
            with self.subTest(options=options), self.assertRaises(RunnerError):
                self.dispatch(dry_run=True, provider="gemini", **options)
        self.assertIsNone(_NoRedirects().redirect_request(None, None, 302, "", {}, "http://elsewhere.invalid/"))

    def test_scrubbing_and_concurrent_isolation_preserve_input_order(self):
        os.environ["OPENAI_API_KEY"] = MOCK_KEY
        jobs = [
            {"job_id": f"job-{index}", "panelist": {"panelist_id": f"persona-{index}"},
             "exposure": {"body": f"Lamp description {index}", "variant_id": "option-1",
                          "variant_map": {"option-1": "hidden-canonical"}, "contentHash": "hidden-hash",
                          "notes": ["file:///tmp/local.png", "assets/asset.png", "https://example.org/page"]},
             "claim_map": {"claim-1": "hidden-claim"},
             "scenario": {"scenario_id": "scenario-1", "local_path": "/local/secret"},
             "saliency_condition": 2, "intended_attention_target": "hidden-target",
             "public_thread_context": [{"text": "I saw this.", "private_thought": "hidden-thought"}]}
            for index in range(2)
        ]
        self.jobs.write_text(json.dumps({"schema_version": "content-simulation-jobs-v1", "jobs": jobs}))
        barrier = Barrier(2, timeout=3)

        def transport(request, _timeout):
            job = request_job(request, "openai")
            index = int(job["job_id"][-1])
            self.assertEqual(job["panelist_id"], f"persona-{index}")
            self.assertEqual(job["scenario_id"], "scenario-1")
            self.assertEqual(job["variant_id"], "option-1")
            self.assertEqual(job["public_thread_context"], [{"text": "I saw this."}])
            self.assertEqual(job["exposure"]["notes"], [
                "[local path removed]", "assets/asset.png", "https://example.org/page",
            ])
            self.assertNotIn("hidden-", json.dumps(job))
            self.assertNotIn(f"Lamp description {1 - index}", json.dumps(job))
            self.assertNotIn("/local/", json.dumps(job))
            barrier.wait()
            return provider_answer("openai", json.dumps({"reaction": f"response-{index}"}))

        self.dispatch(transport=transport, max_workers=2)
        self.assertEqual([row["reaction"] for row in self.rows()], ["response-0", "response-1"])

    def test_marketing_copy_and_job_id_reach_model_verbatim_with_redaction_counts(self):
        os.environ["OPENAI_API_KEY"] = MOCK_KEY
        copy = "Only $9 /month. Join /r/skincare or see acme.com/deals.html"
        job_id = "jobs/promotion.html"
        references = [
            f"{MAC_HOME}alice/brief.txt", "~/Desktop/ad.png", "file:///tmp/secret.csv",
            rf"{WIN_HOME}Alice\notes.txt", r"\\agency-server\share\brief.txt", r"~\Desktop\notes.txt",
            "--input=/Volumes/work/ad.png", "Attachment:/srv/files/source.csv", "https://acme.com/?next=/tmp/offers",
            "acme.com/search?next=/home/offers", "/collections/skincare/serums",
            f'"{MAC_HOME}Alice Smith/Q3 brief.docx"', "`/Volumes/Shared Drive/Brand notes.md`",
            r"'C:\Program Files\Campaign Tool\sample.txt'",
            f"<p>{MAC_HOME}alice/brief.txt</p>", f"**{MAC_HOME}alice/brief.txt**",
            "|/home/bob/a.csv|", f"@{MAC_HOME}alice/a",
            "https://acme.com/deals.html|/home/bob/a.csv|",
            "/workspace/client/brief.txt", "/data/exports/q4.csv", "/app/runs/job.json",
        ]
        self.prompt.write_text("Write a reaction. Reference `/mnt/agency files/input.txt`", encoding="utf-8")
        self.jobs.write_text(json.dumps([{
            "job_id": job_id,
            "content": copy,
            "references": references,
            "assetPath": "assets/campaign.png",
        }]))

        def transport(request, _timeout):
            self.assertIn("[local path removed]", json.loads(request.data)["messages"][0]["content"])
            self.assertNotIn("/mnt/agency", request.data.decode())
            self.assertEqual(request_job(request, "openai"), {
                "job_id": job_id,
                "content": copy,
                "references": ["[local path removed]"] * 6 + [
                    "--input=[local path removed]", "Attachment:[local path removed]", *references[8:11],
                    '"[local path removed]"', "`[local path removed]`", "'[local path removed]'",
                    "<p>[local path removed]</p>", "**[local path removed]**",
                    "|[local path removed]|", "@[local path removed]",
                    "https://acme.com/deals.html|[local path removed]|",
                    *(["[local path removed]"] * 3),
                ],
            })
            return provider_answer("openai", "{}")

        for options in ({"dry_run": True}, {"transport": transport}):
            with self.subTest(dry_run=options.get("dry_run", False)):
                result = self.dispatch(**options)
                self.assertEqual(result["local_paths_redacted"], 20)
                self.assertEqual(result["metadata_fields_removed"], 1)
        self.assertEqual(self.rows()[0]["job_id"], job_id)

    def test_round_two_uses_its_own_stance_and_public_replies(self):
        os.environ["GEMINI_API_KEY"] = MOCK_KEY
        self.jobs.write_text(json.dumps({
            "schema_version": "content-simulation-jobs-v1",
            "seeds_by_cell": {"control": ["other cell"]},
            "jobs": [{
                "job_id": "r2-0001", "round": 2,
                "exposure": {"variant_id": "option-1", "body": "A lamp trial for the lobby."},
                "round1_stance": {"action": "ignore", "artifact_text": "I would keep scrolling."},
                "public_thread_context": {"critical_replies": [{"text": "Will it fit?"}]},
            }],
        }))

        def transport(request, _timeout):
            packet = request_job(request, "gemini")
            self.assertNotIn("seeds_by_cell", packet)
            self.assertEqual(packet["round1_stance"]["action"], "ignore")
            self.assertEqual(packet["public_thread_context"]["critical_replies"][0]["text"], "Will it fit?")
            return provider_answer("gemini", '{"completed_at":"2026-01-01T00:00:00Z"}')

        self.dispatch(provider="gemini", transport=transport)
        self.assertEqual(self.rows()[0]["completed_at"], "2026-01-01T00:00:00Z")
        self.assertNotIn("collected_at", self.rows()[0])

    def test_real_ask_plan_joins_only_assigned_profile_and_aggregates(self):
        os.environ["ANTHROPIC_API_KEY"] = MOCK_KEY
        source = self.root / "request.json"
        source.write_text(json.dumps({
            "question": "Would you read the LampCo guide?",
            "audience": {"description": "Fictional theater crew", "profiles": [
                {"name": "Stage manager"}, {"name": "Lighting designer"},
            ]},
            "preset": "custom", "count": 2,
        }))
        run = [sys.executable, "-m", "soundingroom", "ask"]
        subprocess.run([*run, "plan", str(source), "--out", str(self.jobs)],
                       cwd=ROOT, capture_output=True, check=True)
        seen = set()

        def transport(request, _timeout):
            packet = request_job(request, "anthropic")
            self.assertEqual(packet["request"]["question"], "Would you read the LampCo guide?")
            self.assertEqual(packet["profile_id"], packet["profile"]["profile_id"])
            self.assertNotIn("profiles", packet)
            self.assertNotIn("jobs", packet)
            seen.add(packet["profile"]["display_name"])
            return provider_answer("anthropic", '{"reaction":"I would skim it.", "stance":"mixed"}')

        self.dispatch(provider="anthropic", transport=transport, max_workers=1)
        self.assertEqual(seen, {"Stage manager", "Lighting designer"})
        subprocess.run([*run, "aggregate", str(self.jobs), "--responses", str(self.output),
                        "--out", str(self.root / "summary.json")], cwd=ROOT, capture_output=True, check=True)

    def test_focus_packet_keeps_only_own_private_context(self):
        os.environ["OPENAI_API_KEY"] = MOCK_KEY
        self.jobs.write_text(json.dumps({
            "participant": {"participant_id": "seat-1", "display_name": "Fictional Riley"},
            "topic_id": "topic-1", "round": 2, "moderator_prompt": "What would you try next?",
            "baseline": {"participant_id": "seat-1", "private_baseline_note": "Own baseline"},
            "prior_turns": [
                {"participant_id": "seat-2", "private_thought": "Other private turn"},
                {"participant_id": "seat-1", "private_thought": "Own prior turn"},
            ],
            "public_history": [{"participant_id": "seat-2", "text": "Can we dim it?",
                                "private_thought": "Other private thought", "stance_now": "supportive"}],
            "unplanned_private_notes": ["Other private notes"],
        }))

        def transport(request, _timeout):
            packet = request_job(request, "openai")
            self.assertEqual(packet["baseline"]["private_baseline_note"], "Own baseline")
            self.assertEqual(packet["prior_turns"][0]["private_thought"], "Own prior turn")
            self.assertEqual(packet["public_history"], [{"participant_id": "seat-2", "text": "Can we dim it?"}])
            self.assertNotIn("Other private", json.dumps(packet))
            return provider_answer("openai", '{"private_thought":"I would check the controls."}')

        self.dispatch(transport=transport)
        self.assertEqual(self.rows()[0]["participant_id"], "seat-1")
        self.assertEqual(self.rows()[0]["job_id"], "topic-1-r2-seat-1")

    def test_invalid_responses_preserve_previous_output(self):
        os.environ["OPENAI_API_KEY"] = MOCK_KEY
        self.output.write_text("previous output\n")
        existing = set(self.root.iterdir())
        for answer in ("[]", '{"unfinished":', '{"x": 1, "x": 2}', '{"x": NaN}', '{"x": 1e999}',
                       '{} trailing text', '{"job_id":"different-job"}'):
            with self.subTest(answer=answer), self.assertRaises(RunnerError):
                self.dispatch(transport=lambda *_: provider_answer("openai", answer))
            self.assertEqual(self.output.read_text(), "previous output\n")
            self.assertEqual(set(self.root.iterdir()), existing)

    def test_failed_atomic_replace_cleans_temp_file_and_keeps_prior_output(self):
        os.environ["OPENAI_API_KEY"] = MOCK_KEY
        self.output.write_text("previous output\n")
        existing = set(self.root.iterdir())
        with patch("soundingroom.runner.Path.replace", side_effect=PermissionError):
            with self.assertRaisesRegex(RunnerError, "Unable to publish"):
                self.dispatch(transport=lambda *_: provider_answer("openai", "{}"))
        self.assertEqual(self.output.read_text(), "previous output\n")
        self.assertEqual(set(self.root.iterdir()), existing)

    def test_errors_and_provider_echo_do_not_expose_credentials(self):
        os.environ["OPENAI_API_KEY"] = MOCK_KEY

        def http_error(request, _timeout):
            raise HTTPError(request.full_url, 429, MOCK_KEY, {"Authorization": f"Bearer {MOCK_KEY}"}, None)

        def unexpected_error(_request, _timeout):
            raise RuntimeError(f"Details with {MOCK_KEY}")

        transports = (http_error, unexpected_error,
                      lambda *_: provider_answer("openai", json.dumps({"echo": MOCK_KEY})))
        for transport in transports:
            with self.subTest(transport=transport), self.assertRaises(RunnerError) as caught:
                self.dispatch(transport=transport)
            self.assertNotIn(MOCK_KEY, str(caught.exception))
            self.assertIsNone(caught.exception.__context__)
            self.assertFalse(self.output.exists())

        self.prompt.write_text(f"Credential material appeared here: {MOCK_KEY}")
        with self.assertRaisesRegex(RunnerError, "Remove credential material"):
            self.dispatch(transport=self.network)
        self.prompt.write_text("Write a response.", encoding="utf-8")
        os.environ["GOOGLE_API_KEY"] = google_key = "fictional-google-secret"
        with self.assertRaisesRegex(RunnerError, "returned credential material") as caught:
            self.dispatch(transport=lambda *_: provider_answer("openai", json.dumps({"echo": google_key})))
        self.assertNotIn(google_key, str(caught.exception))
        self.assertFalse(self.output.exists())

    def test_output_refuses_input_paths_symlinks_and_hardlinks(self):
        alias = self.root / "alias"
        alias.symlink_to(self.prompt)
        hardlink = self.root / "hardlink"
        hardlink.hardlink_to(self.jobs)
        for output_path in (self.jobs, self.prompt, alias, hardlink):
            with self.subTest(output_path=output_path), self.assertRaisesRegex(RunnerError, "must be separate"):
                self.dispatch(output_path=output_path, dry_run=True)

    def test_invalid_input_is_rejected_before_network(self):
        os.environ["OPENAI_API_KEY"] = MOCK_KEY
        inputs = [
            '{"jobs": []}', '{"jobs":[{}, 1]}', '[{"job_id":"x"},{"job_id":"x"}]',
            '{"schema_version":"content-simulation-jobs-v1","jobs":[{"job_id":"x",'
            '"exposure":{"variant_id":"control"}}]}',
        ]
        for raw in inputs:
            with self.subTest(raw=raw), self.assertRaises(RunnerError):
                self.jobs.write_text(raw)
                self.dispatch()
        self.assertFalse(self.output.exists())


if __name__ == "__main__":
    unittest.main()
