"""Pipe-level conformance for the standalone SoundingRoom MCP server."""

from importlib.metadata import PackageNotFoundError, version
import json
import os
from pathlib import Path
from shutil import copy2, copytree, ignore_patterns
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from soundingroom import mcp_server

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = Path(mcp_server.__file__)
UNIFIED_ENTRY = ("-m", "soundingroom", "mcp")
RUNNER = "soundingroom_run_isolated_workers"
KEY_NAMES = ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY", "APIFY_TOKEN")
SKILLS = {
    "ask-the-panel", "audience-ad-testing-lab", "audience-data-lab", "audience-panel-builder",
    "content-simulator", "crisis-simulator", "focus-group-moderator",
    "real-world-outcome-data-prep", "soundingroom-help", "soundingroom-mode",
}


def request(method, params=None, *, ident=1):
    message = {"jsonrpc": "2.0", "method": method}
    if ident is not None:
        message["id"] = ident
    if params is not None:
        message["params"] = params
    return message


def encode(message, framed=False):
    payload = message if isinstance(message, bytes) else json.dumps(message, ensure_ascii=False).encode("utf-8")
    return (f"Content-Length: {len(payload)}\r\n\r\n".encode("ascii") + payload
            if framed else payload + b"\n")


def decode_frames(raw, framed):
    if not framed:
        return [json.loads(line) for line in raw.splitlines()]
    messages = []
    while raw:
        header, separator, raw = raw.partition(b"\r\n\r\n")
        if not separator or not header.startswith(b"Content-Length: "):
            raise AssertionError(f"Unexpected MCP frame header: {header[:120]!r}")
        count = int(header.split(b":", 1)[1].strip())
        if len(raw) < count:
            raise AssertionError("Partial MCP response body")
        messages.append(json.loads(raw[:count]))
        raw = raw[count:]
    return messages


def content_request():
    return {
        "schema_version": "content-simulation-request-v1",
        "simulation_id": "mcp-smoke",
        "title": "Trail bulletin",
        "channel": "email",
        "panel_preset": "pulse",
        "panel_source": {"type": "inline", "description": "Volunteer park stewards"},
        "variants": [{"variant_id": "v1", "label": "First draft", "body": "Bring water to the trail cleanup."}],
    }


def focus_request():
    return {
        "title": "Water stations",
        "decision": "Choose a place to refill water bottles.",
        "stimulus": "Install one bottle filler near the trail map.",
        "discussion_guide": [
            {"title": "Placement", "question": "Where would you fill a bottle?"},
            {"title": "Upkeep", "question": "How would you report a station that needs cleaning?"},
        ],
        "audience": {
            "name": "Trail volunteers", "description": "Volunteers who tend the trail",
            "profiles": [
                {"name": f"Volunteer {number}", "segment": "Stewards", "role": role}
                for number, role in enumerate(("Guide", "Caretaker", "Organizer", "Ranger"), 1)
            ],
        },
        "timestamp": "2026-07-02T12:00:00Z",
    }


class MCPConformance(unittest.TestCase):
    def setUp(self):
        parent = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.workspace = parent / "workspace"
        self.outside = parent / "outside"
        self.workspace.mkdir()
        self.outside.mkdir()
        self.env = {
            key: value for key, value in os.environ.items()
            if key not in (*KEY_NAMES, "SOUNDINGROOM_ROOT", "SOUNDINGROOM_ALLOW_API_RUNNER", "SUM_REPO",
                           "SOUNDINGROOM_SUM_REPO",
                           "SOUNDINGROOM_SUM_MODEL_PATH", "SOUNDINGROOM_SSR_MODEL_PATH")
        }
        self.env["PYTHONDONTWRITEBYTECODE"] = "1"

    def write_json(self, name, data):
        path = self.workspace / name
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def process(self, payload=b"", *, options=(), env=None, confined=True, entry=None, cwd=None):
        flags = ["--workspace-root", str(self.workspace)] if confined else []
        completed = subprocess.run(
            [sys.executable, "-B", *(entry or [str(SCRIPT)]), *flags, *options],
            input=payload, cwd=cwd or self.workspace, env=self.env if env is None else env,
            capture_output=True, timeout=25, check=False,
        )
        return completed

    def exchange(self, *messages, framed=False, **options):
        completed = self.process(b"".join(encode(message, framed) for message in messages), **options)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        if options.get("confined", True):
            self.assertEqual(completed.stderr, b"")
        else:
            self.assertIn(b"Warning: MCP has no workspace root", completed.stderr)
        return decode_frames(completed.stdout, framed)

    def call(self, tool, arguments=None, *, expect_error=False, framed=False, **options):
        [response] = self.exchange(request("tools/call", {"name": tool, "arguments": arguments or {}}),
                                   framed=framed, **options)
        self.assertIn("result", response, response)
        result = response["result"]
        self.assertEqual(result["isError"], expect_error, result)
        self.assertEqual(len(result["content"]), 1)
        item = result["content"][0]
        self.assertEqual(item["type"], "text")
        self.assertEqual(json.loads(item["text"]), result["structuredContent"])
        return result["structuredContent"]

    def fake_script(self, content):
        repo = self.outside / "plugin"
        scripts = repo / "skills" / "soundingroom-mode" / "scripts"
        scripts.mkdir(parents=True)
        (scripts / "soundingroom_session.py").write_text(content, encoding="utf-8")
        return ("--repo-root", str(repo))

    def test_newline_lifecycle_and_catalog(self):
        initialized, ping, listed = self.exchange(
            request("initialize", {"protocolVersion": "2025-03-26"}),
            request("notifications/initialized", ident=None),
            request("ping", ident="ping"),
            request("tools/list", ident=3),
        )
        self.assertEqual(initialized["result"], {
            "protocolVersion": "2025-03-26", "capabilities": {"tools": {}, "resources": {}},
            "serverInfo": {"name": "soundingroom-mcp", "version": "2.3.1"},
        })
        self.assertEqual(ping, {"jsonrpc": "2.0", "id": "ping", "result": {}})
        tools = {tool["name"]: tool for tool in listed["result"]["tools"]}
        self.assertEqual(len(tools), 19)
        self.assertNotIn(RUNNER, tools)
        schema = tools["soundingroom_run_content_saliency"]["inputSchema"]
        self.assertFalse(schema["additionalProperties"])
        self.assertEqual(schema["properties"]["responses"]["items"]["type"], "string")
        self.assertEqual(schema["properties"]["timeout_seconds"]["maximum"], 600)
        self.assertEqual(set(schema["required"]), {"plan", "provider", "responses"})

    def test_content_length_lifecycle_and_unicode_ids(self):
        initialized, ping, listed, resource = self.exchange(
            request("initialize", {"protocolVersion": "2024-11-05"}),
            request("notifications/initialized", ident=None),
            request("ping", ident="café"),
            request("tools/list", ident=3),
            request("resources/read", {"uri": "soundingroom://skills/ask-the-panel/SKILL.md"}),
            framed=True,
        )
        self.assertEqual(initialized["result"]["protocolVersion"], "2024-11-05")
        self.assertEqual(ping["id"], "café")
        self.assertTrue(listed["result"]["tools"])
        self.assertIn("# Ask the Panel", resource["result"]["contents"][0]["text"])

    def test_mixed_framing_and_version_fallback(self):
        payload = (
            encode(request("initialize", {"protocolVersion": "9999-01-01"}))
            + encode(request("ping", ident="framed"), framed=True)
        )
        completed = self.process(payload)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        line, _, remainder = completed.stdout.partition(b"\n")
        self.assertEqual(json.loads(line)["result"]["protocolVersion"], "2025-03-26")
        self.assertEqual(decode_frames(remainder, True)[0]["id"], "framed")

    def test_malformed_unknown_and_batch_messages_keep_server_running(self):
        for framed in (False, True):
            with self.subTest(framed=framed):
                malformed, invalid, unknown, batch, ping = self.exchange(
                    b'{"bad":',
                    {},
                    request("no/such/method", ident=2),
                    [request("ping", ident=3), request("notifications/initialized", ident=None)],
                    request("ping", ident=4),
                    framed=framed,
                )
                self.assertEqual(malformed["error"]["code"], -32700)
                self.assertEqual(invalid["error"]["code"], -32600)
                self.assertEqual(unknown["error"]["code"], -32601)
                self.assertEqual(batch, [{"jsonrpc": "2.0", "id": 3, "result": {}}])
                self.assertEqual(ping["result"], {})

    def test_bad_content_length_header_stops_the_stream(self):
        for length in (b"invalid", str(mcp_server.MAX_FRAME + 1).encode(), b"1" * 9000):
            with self.subTest(length_bytes=len(length)):
                header = b"Content-Length: " + length + b"\r\n\r\n"
                completed = self.process(header + encode(request("ping")))
                self.assertEqual(completed.returncode, 0, completed.stderr)
                [malformed] = decode_frames(completed.stdout, True)
                self.assertEqual(malformed["error"]["code"], -32700)

    def test_static_resource_allowlist(self):
        [response] = self.exchange(request("resources/list"))
        base = "soundingroom://"
        expected = {base + f"skills/{skill}/SKILL.md" for skill in SKILLS}
        expected.update({base + "docs/how-it-works", base + "docs/agency-platform-deployment"})
        resources = response["result"]["resources"]
        self.assertEqual({item["uri"] for item in resources}, expected)
        for uri in sorted(expected):
            with self.subTest(uri=uri):
                [response] = self.exchange(request("resources/read", {"uri": uri}))
                [data] = response["result"]["contents"]
                self.assertEqual(data["mimeType"], "text/markdown")
                self.assertEqual(data["uri"], uri)
                self.assertTrue(data["text"].strip())
        for uri in ("skills/../README.md", "skills/%2e%2e/SKILL.md", "skills/other/SKILL.md", "docs/README"):
            with self.subTest(uri=uri):
                [response] = self.exchange(request("resources/read", {"uri": base + uri}))
                self.assertEqual(response["error"]["code"], -32602)

    def test_resources_reject_symlinks_outside_repo(self):
        repo = self.outside / "plugin"
        (repo / "skills").mkdir(parents=True)
        (repo / "docs").mkdir()
        target = self.write_json("other.json", {"test": "different file"})
        (repo / "docs/how-it-works.md").symlink_to(target)
        [response] = self.exchange(
            request("resources/read", {"uri": "soundingroom://docs/how-it-works"}),
            options=("--repo-root", str(repo)),
        )
        self.assertEqual(response["error"]["code"], -32602)

    def test_cli_options_and_package_entry_point(self):
        version = self.process(options=("--version",))
        self.assertEqual(version.returncode, 0, version.stderr)
        self.assertEqual(version.stdout, b"soundingroom-mcp 2.3.1\n")
        catalog = self.process(options=("--list-tools",))
        self.assertEqual(catalog.returncode, 0, catalog.stderr)
        self.assertEqual(len(json.loads(catalog.stdout)), 19)
        invalid = self.process(options=("--repo-root", str(self.outside)))
        self.assertEqual(invalid.returncode, 2)
        self.assertIn(b"must contain a skills/ directory", invalid.stderr)
        redirected = self.process(env={**self.env, "SOUNDINGROOM_ROOT": str(self.outside)})
        self.assertEqual(redirected.returncode, 2)
        self.assertIn(b"must contain a skills/ directory", redirected.stderr)
        [ping] = self.exchange(request("ping"), cwd=ROOT, entry=UNIFIED_ENTRY)
        self.assertEqual(ping["result"], {})

    def test_explicit_repo_root_takes_precedence_over_environment(self):
        result = self.process(options=("--repo-root", str(ROOT), "--list-tools"),
                              env={**self.env, "SOUNDINGROOM_ROOT": str(self.outside)})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(json.loads(result.stdout)), 19)

    def test_doctor_and_skill_registry(self):
        fake_key = "fictional-mcp-doctor-token-125"
        doctor = self.call("soundingroom_doctor", env={**self.env, "OPENAI_API_KEY": fake_key})
        self.assertEqual(set(doctor["skills"]), SKILLS)
        self.assertTrue(doctor["ready"])
        self.assertEqual(doctor["missing_scripts"], [])
        self.assertEqual(doctor["agents"], {"soundingroom-agent": True})
        self.assertEqual(doctor["python"], sys.version.split()[0])
        self.assertTrue(doctor["api_keys"]["OPENAI_API_KEY"])
        self.assertFalse(doctor["api_keys"]["ANTHROPIC_API_KEY"])
        self.assertNotIn(fake_key, json.dumps(doctor))
        self.assertEqual(set(doctor["clis"]), {"claude", "codex", "gemini"})
        self.assertTrue(all(type(value) is bool for value in doctor["optional_modules"].values()))
        listing = self.call("soundingroom_list_skills")
        self.assertEqual({skill["slug"] for skill in listing["skills"]}, SKILLS)
        focus = next(skill for skill in listing["skills"] if skill["slug"] == "focus-group-moderator")
        self.assertEqual(focus["display_name"], "Focus Group Moderator")
        self.assertIn("4–8 audience personas", focus["description"])
        self.assertIn("moderated-focus-group", {playbook["slug"] for playbook in listing["playbooks"]})
        partial = self.outside / "partial"
        for path in [*(f"skills/{slug}/SKILL.md" for slug in SKILLS), "agents/soundingroom-agent.md"]:
            item = partial / path
            item.parent.mkdir(parents=True, exist_ok=True)
            item.touch()
        incomplete = self.call("soundingroom_doctor", options=("--repo-root", str(partial)))
        self.assertTrue(all(incomplete["skills"].values()))
        self.assertFalse(incomplete["ready"])
        self.assertIn("skills/audience-ad-testing-lab/scripts/render-dashboard.py", incomplete["missing_scripts"])

    def test_mode_doctor_uses_workspace_when_launched_elsewhere(self):
        panel = self.write_json("saved-audience-panel.json", {})
        found = self.call("soundingroom_mode_doctor", cwd=ROOT, framed=True)
        self.assertTrue(found["result"]["ready"])
        self.assertEqual(found["result"]["saved_panels"], [str(panel)])

    def test_scrub_transcript_via_real_script(self):
        source = self.workspace / "voice.md"
        source.write_text(
            "Guide: Contact me at guide@example.invalid to discuss the trail signage. "
            "The volunteer map needs a clearer meeting point for first-time stewards.\n",
            encoding="utf-8",
        )
        result = self.call("soundingroom_scrub_transcript", {"input": source.name, "permissioned": True})
        output = (self.workspace / "voicebank-bundle.json").read_text(encoding="utf-8")
        self.assertNotIn("guide@example.invalid", output)
        self.assertIn("clearer meeting point", output)
        self.assertEqual(result["result"]["redaction_counts"]["email"], 1)
        self.assertEqual(result["result"]["status"], "prepared")

    def test_focus_group_plan_and_packet_via_real_scripts(self):
        source = self.write_json("request.json", focus_request())
        plan = self.call("soundingroom_plan_focus_group", {"request": source.name, "output": "plan.json"})
        plan_path = Path(plan["outputs"]["output"])
        prepared = json.loads(plan_path.read_text(encoding="utf-8"))
        self.assertEqual(len(prepared["participants"]), 4)
        self.assertEqual(prepared["title"], "Water stations")
        seeds = self.write_json("baselines.json", [
            {
                "participant_id": person["participant_id"], "stance": "mixed", "confidence": 65,
                "top_objection": "One station could cause a queue.",
                "private_baseline_note": f"A separate thought for seat {index}.",
                "timestamp": "2026-07-02T12:00:00Z",
            }
            for index, person in enumerate(prepared["participants"], 1)
        ])
        lock = self.workspace / "lock.json"
        completed = subprocess.run(
            [sys.executable, "-B", str(ROOT / "skills/focus-group-moderator/scripts/plan_focus_group.py"),
             "seal-baselines", str(plan_path), str(seeds), "--out", str(lock)],
            capture_output=True, timeout=10, env=self.env, check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        discussion = self.write_json("discussion.json", [])
        participant_id = prepared["participants"][0]["participant_id"]
        packet = self.call("soundingroom_focus_group_packet", {
            "plan": plan_path.name, "round0": lock.name, "discussion": discussion.name,
            "participant_id": participant_id, "topic_id": "topic-1", "round": 1,
            "moderator_prompt": "Where would you refill a bottle during a cleanup?",
        })["result"]
        self.assertEqual(packet["participant"]["participant_id"], participant_id)
        self.assertEqual(packet["baseline"]["private_baseline_note"], "A separate thought for seat 1.")
        self.assertNotIn("A separate thought for seat 2.", json.dumps(packet))
        self.assertEqual(packet["public_history"], [])

    def test_content_plan_via_real_script(self):
        source = self.write_json("request.json", content_request())
        result = self.call("soundingroom_plan_content_sim", {
            "request": source.name, "output_dir": "content", "sampling_mode": "verbalized",
        }, framed=True)
        self.assertIn("Planned model calls:", result["stdout"])
        run = Path(result["outputs"]["output_dir"])
        plan = json.loads((run / "simulation-plan.json").read_text(encoding="utf-8"))
        self.assertEqual(plan["simulation_id"], "mcp-smoke")
        self.assertEqual(plan["sampling_mode"], "verbalized")
        self.assertTrue((run / "round1-jobs.json").is_file())

    def test_ask_plan_via_real_script(self):
        source = self.write_json("ask.json", {
            "question": "What belongs on the volunteer bulletin?",
            "content": "Next cleanup starts at the north trailhead.",
            "audience": {"name": "Trail stewards", "description": "Volunteers who tend the trail"},
        })
        plan = self.call("soundingroom_plan_ask_panel", {"request": source.name, "output": "ask-plan.json"})
        raw = Path(plan["outputs"]["output"]).read_text(encoding="utf-8")
        self.assertEqual(json.loads(raw)["schema_version"], "ask-the-panel-plan-v1")

    def test_invalid_arguments_are_tool_errors(self):
        for supplied, match in (
            ({"input": "note\0.txt"}, "no NUL"),
            ({"output": "new.json"}, "Missing required"),
            ({"input": "note.txt", "permissioned": "yes"}, "boolean"),
            ({"input": "note.txt", "extra_args": ["--disable-pii-scrub"]}, "unsupported"),
            ({"input": "note.txt", "timeout_seconds": 601}, "supported range"),
            ({"input": "note.txt", "timeout_seconds": True}, "integer"),
        ):
            with self.subTest(supplied=supplied):
                result = self.call("soundingroom_scrub_transcript", supplied, expect_error=True)
                self.assertIn(match, result["error"])

    def test_workspace_rejects_outside_traversal_and_symlink_paths(self):
        outside = self.outside / "notes.txt"
        outside.write_text("An unrelated workspace file.", encoding="utf-8")
        (self.workspace / "shortcut.txt").symlink_to(outside)
        for path, match in ((str(outside), "outside"), ("../outside/notes.txt", "traversal"),
                            ("shortcut.txt", "outside")):
            with self.subTest(path=path):
                result = self.call("soundingroom_scrub_transcript", {"input": path}, expect_error=True)
                self.assertIn(match, result["error"])
        source = self.workspace / "inside.txt"
        source.touch()
        (self.workspace / "linked-output.json").symlink_to(outside)
        result = self.call("soundingroom_scrub_transcript", {
            "input": source.name, "output": "linked-output.json",
        }, expect_error=True)
        self.assertIn("outside", result["error"])
        self.assertEqual(outside.read_text(encoding="utf-8"), "An unrelated workspace file.")

    def test_multiple_workspace_roots_allow_paths_in_second_root(self):
        panel = self.outside / "saved-audience-panel.json"
        panel.touch()
        result = self.call("soundingroom_mode_doctor", {"search_dir": str(self.outside)},
                           options=("--workspace-root", str(self.outside)))
        self.assertEqual(result["result"]["saved_panels"], [str(panel)])
        unrestricted = self.call("soundingroom_mode_doctor", {"search_dir": str(self.outside)}, confined=False)
        self.assertEqual(unrestricted["result"]["saved_panels"], [str(panel)])
        rejected = self.call("soundingroom_mode_doctor", {"search_dir": "../outside"},
                             confined=False, expect_error=True)
        self.assertIn("traversal", rejected["error"])

    def test_plugin_root_never_writable_even_when_workspace_allows_it(self):
        target = ROOT / "README.md"
        original = target.read_bytes()
        transcript = self.workspace / "transcript.txt"
        transcript.touch()
        (self.workspace / "artifact.json").symlink_to(target)
        for confined, paths, output in (
            (False, (), str(target)),
            (False, (), "artifact.json"),
            (True, ("--workspace-root", str(ROOT)), str(target)),
        ):
            result = self.call("soundingroom_scrub_transcript", {
                "input": transcript.name, "output": output,
            }, confined=confined, options=paths, expect_error=True)
            self.assertIn("plugin root", result["error"])
        self.assertEqual(target.read_bytes(), original)

    def test_content_plan_checks_embedded_reads_and_implicit_writes(self):
        external = self.outside / "external.json"
        external.write_text("{}", encoding="utf-8")
        content = content_request()
        content["panel_source"] = {"type": "saved_panel_json", "path": str(external)}
        source = self.write_json("request.json", content)
        result = self.call("soundingroom_plan_content_sim", {
            "request": source.name, "output_dir": "run",
        }, expect_error=True)
        self.assertIn("outside", result["error"])

        self.write_json(source.name, content_request())
        run = self.workspace / "run"
        run.mkdir()
        repo = self.outside / "plugin"
        (repo / "skills").mkdir(parents=True)
        protected = repo / "existing.json"
        protected.write_text("{}", encoding="utf-8")
        (run / "simulation-plan.json").symlink_to(protected)
        result = self.call("soundingroom_plan_content_sim", {
            "request": source.name, "output_dir": run.name,
        }, confined=False, options=("--repo-root", str(repo)), expect_error=True)
        self.assertIn("plugin root", result["error"])
        self.assertFalse((run / "round1-jobs.json").exists())
        self.assertEqual(protected.read_text(encoding="utf-8"), "{}")

    def test_overlay_paths_and_executable_sum_checkout_are_validated(self):
        args = {"plan": "plan.json", "responses": ["responses.jsonl"]}
        result = self.call("soundingroom_run_content_saliency", {
            **args, "provider": "imported_heatmap", "overlays": [f"v1={self.outside / 'overlay.png'}"],
        }, expect_error=True)
        self.assertIn("outside", result["error"])
        result = self.call("soundingroom_run_content_saliency", {
            **args, "provider": "sum", "sum_repo": "checkout",
        }, expect_error=True)
        self.assertIn("operator must configure SOUNDINGROOM_SUM_REPO", result["error"])
        result = self.call("soundingroom_run_content_saliency", {
            **args, "provider": "sum", "sum_repo": "legacy-checkout",
        }, env={**self.env, "SOUNDINGROOM_SUM_REPO": str(self.workspace / "checkout"),
                "SUM_REPO": str(self.workspace / "legacy-checkout")}, expect_error=True)
        self.assertIn("must match the server operator's SOUNDINGROOM_SUM_REPO", result["error"])

    def test_worker_requires_both_opt_ins_and_delegates_dry_run(self):
        enabled = {**self.env, "SOUNDINGROOM_ALLOW_API_RUNNER": "1"}
        for options, env in (((), self.env), (("--allow-network-llm",), self.env), ((), enabled)):
            with self.subTest(options=options, environment_opt_in=(env is enabled)):
                [catalog] = self.exchange(request("tools/list"), options=options, env=env)
                self.assertNotIn(RUNNER, {tool["name"] for tool in catalog["result"]["tools"]})
                result = self.call(RUNNER, expect_error=True, options=options, env=env)
                self.assertIn("--allow-network-llm", result["error"])
                self.assertIn("SOUNDINGROOM_ALLOW_API_RUNNER=1", result["error"])
        options = ("--allow-network-llm",)
        [catalog] = self.exchange(request("tools/list"), options=options, env=enabled)
        names = {tool["name"] for tool in catalog["result"]["tools"]}
        self.assertEqual(len(names), 20)
        self.assertIn(RUNNER, names)
        jobs = self.write_json("jobs.json", [{"job_id": "job-1", "question": "When would you volunteer?"}])
        (self.workspace / "prompt.txt").write_text("Return one simulated reaction as JSON.", encoding="utf-8")
        args = {
            "jobs_path": jobs.name, "prompt_path": "prompt.txt", "output_path": "reactions.jsonl",
            "model": "fictional-model", "provider": "openai", "dry_run": True,
        }
        blocked = self.call(RUNNER, {**args, "output_path": str(self.outside / "reactions.jsonl")},
                            expect_error=True, options=options, env=enabled)
        self.assertIn("outside", blocked["error"])
        for entry, env in (([str(SCRIPT)], enabled), (UNIFIED_ENTRY, {**enabled, "PYTHONPATH": str(ROOT)})):
            with self.subTest(entry=entry):
                result = self.call(RUNNER, args, options=options, env=env, entry=entry)
                self.assertEqual(result["job_count"], 1)
                self.assertTrue(result["dry_run"])
        self.assertFalse((self.workspace / "reactions.jsonl").exists())

    def test_subprocess_output_is_bounded_and_secrets_are_redacted(self):
        secrets = {name: f"fictional-key-{index}-926581" for index, name in enumerate(KEY_NAMES)}
        self.write_json("fake-secrets.json", list(secrets.values()))
        options = self.fake_script(
            "import json, os, pathlib, sys\n"
            "fake_keys = json.loads(pathlib.Path('fake-secrets.json').read_text())\n"
            f"present = any(name in os.environ for name in {KEY_NAMES!r})\n"
            "print(json.dumps({'present': present, 'examples': fake_keys, 'mapping': {fake_keys[0]: True}}))\n"
            "print(' '.join(fake_keys) + ' ' + 'x' * 2000000, file=sys.stderr)\n"
            "raise SystemExit(2)\n"
        )
        result = self.call("soundingroom_mode_doctor", expect_error=True, options=options,
                           env={**self.env, **secrets})
        wire = json.dumps(result)
        for value in secrets.values():
            self.assertNotIn(value, wire)
        self.assertFalse(result["result"]["present"])
        self.assertEqual(set(result["result"]["examples"]), {"[redacted]"})
        self.assertTrue(result["result"]["mapping"]["[redacted]"])
        self.assertTrue(result["stderr_truncated"])
        self.assertLessEqual(len(result["stderr"]), 65536)

    def test_timeout_returns_tool_error_and_releases_stdio_loop(self):
        options = self.fake_script("import time\ntime.sleep(30)\n")
        call, ping = self.exchange(
            request("tools/call", {"name": "soundingroom_mode_doctor", "arguments": {"timeout_seconds": 1}}),
            request("ping", ident=2),
            options=options,
        )
        self.assertTrue(call["result"]["isError"])
        self.assertIn("1-second timeout", call["result"]["structuredContent"]["error"])
        self.assertEqual(ping["result"], {})


class WheelConformance(unittest.TestCase):
    def test_noneditable_wheel_cli_installer_and_mcp(self):
        try:
            setuptools_major = int(version("setuptools").split(".")[0])
            version("wheel")
            version("pip")
        except PackageNotFoundError:
            self.skipTest("Wheel build requires pip, setuptools>=77, and wheel in the test environment.")
        if setuptools_major < 77:
            self.skipTest("Wheel build requires setuptools>=77 in the test environment.")

        root = Path(self.enterContext(TemporaryDirectory())).resolve()
        checkout = root / "checkout"
        checkout.mkdir()
        for name in ("skills", "agents", ".agents", ".claude-plugin", ".codex-plugin", ".github",
                     "soundingroom", "conformance", "docs"):
            copytree(ROOT / name, checkout / name, ignore=ignore_patterns("__pycache__", ".DS_Store"))
        files = ("pyproject.toml", "gemini-extension.json", "LICENSE", "NOTICE",
                 ".gitignore", "README.md", "CONTRIBUTING.md")
        for relative in files:
            destination = checkout / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            copy2(ROOT / relative, destination)

        env = {key: value for key, value in os.environ.items()
               if key not in ("SOUNDINGROOM_ROOT", "PYTHONPATH", "PYTHONHOME", *KEY_NAMES)}
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        workspace = root / "workspace"
        workspace.mkdir()

        def run(command, *, cwd=workspace, payload=None, extra_env=None):
            result = subprocess.run(command, cwd=cwd, env=env | (extra_env or {}), input=payload,
                                    capture_output=True, timeout=120, check=False)
            self.assertEqual(result.returncode, 0, result.stderr.decode(errors="replace"))
            return result.stdout

        # The integration branch generates the official manifest after versioning.
        # Seal this isolated fixture so the wheel test covers audited outcome workflows.
        outcomes = checkout / "skills/real-world-outcome-data-prep"
        run([sys.executable, str(outcomes / "scripts/generate-runtime-release-manifest.py"),
             "--plugin-root", str(checkout), "--output", str(outcomes / "references/runtime-release-manifest.json")])
        wheel_dir = root / "wheel"
        run([sys.executable, "-m", "pip", "wheel", "--no-build-isolation", "--no-deps",
             "--wheel-dir", str(wheel_dir), "."], cwd=checkout)
        self.assertFalse((checkout / "soundingroom/_bundle").exists())
        [wheel] = wheel_dir.glob("*.whl")
        venv = root / "venv"
        run([sys.executable, "-m", "venv", str(venv)])
        bin_dir = venv / ("Scripts" if os.name == "nt" else "bin")
        extension = ".exe" if os.name == "nt" else ""
        python, cli, mcp = [str(bin_dir / (name + extension))
                            for name in ("python", "soundingroom", "soundingroom-mcp")]
        run([python, "-m", "pip", "install", "--no-index", "--no-deps", str(wheel)])
        purelib = Path(run([python, "-I", "-c",
                            "import sysconfig; print(sysconfig.get_path('purelib'))"]).decode().strip())
        (purelib / "skills").mkdir()
        bundle = Path(run([python, "-I", "-c",
                           "from soundingroom.registry import resolve_repo_root; print(resolve_repo_root())"])
                      .decode().strip())
        self.assertTrue(bundle.is_relative_to(venv))
        identity = "conformance/ci_fast_validation.py"
        verified = run([python, str(bundle / identity), "verify-release-identity"])
        self.assertEqual(verified, run([sys.executable, str(checkout / identity), "verify-release-identity"]))
        for name in ("skills", "agents", ".claude-plugin", ".codex-plugin"):
            expected = {path.relative_to(checkout) for path in (checkout / name).rglob("*") if path.is_file()}
            bundled = {path.relative_to(bundle) for path in (bundle / name).rglob("*")
                       if path.is_file() and path.suffix != ".pyc"}
            self.assertEqual(expected, bundled)
        for relative in files[1:]:
            self.assertEqual((bundle / relative).read_bytes(), (checkout / relative).read_bytes())

        doctor = json.loads(run([cli, "doctor", "--json"]))
        self.assertTrue(doctor["ready"])
        self.assertEqual(doctor["core"]["missing"], [])
        skills = json.loads(run([cli, "skills", "--json"]))
        self.assertEqual({skill["slug"] for skill in skills}, SKILLS)

        run([cli, "install", "--target", "claude", "--scope", "project", "--project-dir", str(workspace)])
        installed = workspace / ".claude"
        self.assertEqual({path.name for path in (installed / "skills").iterdir() if path.is_dir()}, SKILLS)
        self.assertEqual((installed / "agents/soundingroom-agent.md").read_bytes(),
                         (bundle / "agents/soundingroom-agent.md").read_bytes())
        self.assertEqual(len(json.loads(run([mcp, "--list-tools"]))), 19)
        [guide] = decode_frames(run([mcp, "--workspace-root", str(workspace)],
                                    payload=encode(request("resources/read", {"uri": mcp_server.DEPLOYMENT_URI}))),
                                framed=False)
        self.assertEqual(guide["result"]["contents"][0]["text"],
                         (bundle / "docs/guides/agency-platform-deployment.md").read_text(encoding="utf-8"))

        transcript = workspace / "transcript.txt"
        transcript.touch()
        override = root / "override"
        (override / "skills").mkdir(parents=True)
        for output, flags, expected in (
            (bundle / "artifact.json", [], "plugin root"),
            (bundle / "artifact.json", ["--repo-root", str(override)], "plugin root"),
            (override / "artifact.json", ["--repo-root", str(override)], "plugin root"),
            (root / "artifact.json", [], "outside"),
        ):
            with self.subTest(output=output, flags=flags):
                boundary = root if expected == "plugin root" else workspace
                call = request("tools/call", {"name": "soundingroom_scrub_transcript",
                                               "arguments": {"input": str(transcript), "output": str(output)}})
                [reply] = decode_frames(run([mcp, "--workspace-root", str(boundary), *flags],
                                              payload=encode(call)), framed=False)
                self.assertTrue(reply["result"]["isError"])
                self.assertIn(expected, reply["result"]["structuredContent"]["error"])
                self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
