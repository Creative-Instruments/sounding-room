"""Contract, CLI and adapter coverage for the SoundingRoom Crisis Simulator."""

import abc
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr
from copy import deepcopy
from html.parser import HTMLParser
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills/crisis-simulator/scripts"
sys.path.insert(0, str(SCRIPTS))
try:
    import crisis_game_master as gm
    import render_crisis_report as renderer
    import run_concordia_crisis as concordia
finally:
    sys.path.remove(str(SCRIPTS))


BRIEF = {
    "title": "Lumen fictional outage",
    "organization": "Lumen",
    "public_incident": "Checkout stopped at the morning rush.",
    "observations": [
        {"text": "Internal incident notes are incomplete.", "audience": ["employees_internal"]},
        {"text": "A queued payment moved to pending.", "audience": ["affected_customers"]},
        {"text": "The second status update is at noon.", "stage": 3},
    ],
    "statements": [
        {"id": "A", "label": "Generic", "text": "We are aware of the situation."},
        {"id": "B", "label": "Specific", "text": "Checkout is offline. We will update you at noon."},
    ],
}
ROSTER = {"profiles": [
    {"id": "customer", "group": "affected_customers", "profile": "Needs checkout access now."},
    {"id": "reporter", "group": "skeptical_journalists", "profile": "Needs a verified timeline."},
    {"id": "employee", "group": "employees_internal", "profile": "Works the support desk."},
]}


def fixture_rows(packets):
    reactions = []
    for packet in packets:
        stage = packet["stage"]
        group = packet["stakeholder"]["group"]
        row = concordia.dry_reaction(packet)
        row.update(
            stance="negative", action="escalate_publicly",
            rationale=f"{group} reaction during stage {stage}.",
            share_publicly=False,
        )
        if stage == 1:
            row["quote_post"] = "Checkout stopped during rush hour."
        elif stage == 2:
            draft = packet["statement"]
            if draft and draft["text"] == BRIEF["statements"][0]["text"]:
                row.update(
                    flags=[{"line": "We are aware", "kind": "evasive_pr", "reason": "No stated owner."}],
                    share_publicly=True,
                    quote_post="We are aware? What is the next step?",
                    follow_up_question="Who answers for the outage?",
                )
            else:
                row.update(stance="reassured", action="reassured_neutral")
        elif stage == 3:
            row["follow_up_question"] = (
                "What time did the outage start?" if group == "skeptical_journalists" else
                "When can affected customers try again?"
            )
        reactions.append(row)
    return reactions


def complete(state):
    for _ in range(3):
        gm.ingest(state, fixture_rows(gm.stage_packets(state)))
    return gm.aggregate(state)


class FileCase(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.folder = Path(self.directory.name)
        self.brief = self.folder / "brief.json"
        self.roster = self.folder / "roster.json"
        self.state = self.folder / "world.json"
        self.out = self.folder / "crisis-run.json"
        gm.write_json(self.brief, BRIEF)
        gm.write_json(self.roster, ROSTER)

    def cli(self, script, *args):
        return subprocess.run(
            [sys.executable, str(SCRIPTS / script), *map(str, args)],
            capture_output=True, text=True, check=False,
        )

    def native(self, command, *args):
        return self.cli("crisis_game_master.py", command, "--state", self.state, *args)

    def init_native(self, preset="pulse"):
        return self.native("init", "--brief", self.brief, "--roster", self.roster, "--preset", preset)

    def concordia_args(self):
        return ["--brief", str(self.brief), "--roster", str(self.roster),
                "--preset", "pulse", "--output", str(self.out)]


class NativeTests(FileCase):
    def test_cli_lifecycle_and_asymmetric_persisted_memory(self):
        start = self.init_native()
        self.assertEqual(start.returncode, 0, start.stderr)
        self.assertEqual(json.loads(start.stdout)["calls_by_stage"], [3, 6, 6])
        packets_path = self.folder / "packets.json"
        reactions_path = self.folder / "reactions.json"
        self.assertEqual(self.native("aggregate", "--output", self.out).returncode, 1)
        for stage in (1, 2, 3):
            got = self.native("stage-packets", "--output", packets_path)
            self.assertEqual(got.returncode, 0, got.stderr)
            packets = gm.read_json(packets_path)
            self.assertEqual(len(packets), 3 if stage == 1 else 6)
            for packet in packets:
                self.assertEqual(packet["stage"], stage)
                group = packet["stakeholder"]["group"]
                fact_text = " ".join(fact["text"] for fact in packet["observations"])
                self.assertEqual("Internal incident notes" in fact_text, group == "employees_internal")
                self.assertEqual("queued payment" in fact_text, group == "affected_customers")
                self.assertEqual("at noon" in fact_text, stage == 3)
                self.assertEqual(len(packet["memory"]), stage - 1)
                for entry in packet["memory"]:
                    self.assertNotIn("variant_id", entry)
                    self.assertIn(group, entry["rationale"])
            if stage == 3:
                self.assertEqual({signal["kind"] for signal in packets[0]["ripple"]},
                                 {"criticism", "quote_post", "press_question"})
                self.assertTrue(all(signal["count"] == 1 for signal in packets[0]["ripple"]))
                self.assertIn("We are aware?", str(packets[0]["ripple"]))
                self.assertEqual(packets[3]["ripple"], [])
                self.assertEqual(packets[3]["memory"][1]["action"], "reassured_neutral")
            gm.write_json(reactions_path, list(reversed(fixture_rows(packets))))
            ingested = self.native("ingest", "--reactions", reactions_path)
            self.assertEqual(ingested.returncode, 0, ingested.stderr)
            persisted = gm.read_json(self.state)
            self.assertEqual(persisted["completed_stage"], stage)
            self.assertEqual(len(persisted["ledgers"]["p0001"]), 1 + 2 * (stage - 1))
        done = self.native("aggregate", "--output", self.out)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(gm.read_json(self.out)["schema_version"], "crisis-run-v1")
        self.assertEqual(self.native("stage-packets", "--output", packets_path).returncode, 1)

    def test_panel_presets_cover_groups_and_custom_scale(self):
        expected = {"pulse": 3, "quick": 18, "standard": 42, "large": 100, "custom": 123}
        for preset, count in expected.items():
            with self.subTest(preset=preset):
                state = gm.initialize(BRIEF, ROSTER["profiles"], preset, 123 if preset == "custom" else None)
                plan = state["plan"]
                self.assertEqual(plan["planned_calls"], 5 * count)
                self.assertEqual(len({member["stakeholder_id"] for member in state["members"]}), count)
                self.assertEqual(sum(plan["group_counts"].values()), count)
                self.assertLessEqual(max(plan["group_counts"].values()) - min(plan["group_counts"].values()), 1)
        large = gm.initialize(BRIEF, ROSTER["profiles"], "large")
        self.assertEqual(sum(row["respondents"] for row in complete(large)["timeline"]), 500)
        with self.assertRaisesRegex(ValueError, "positive integer"):
            gm.initialize(BRIEF, ROSTER["profiles"], "custom", 0)

    def test_combines_saved_v2_v3_json_and_zip_with_roster(self):
        for version in (2, 3):
            with self.subTest(version=version):
                panel = dict(
                    schema_version=f"saved-audience-panel-v{version}",
                    segments=[{"segment_id": "vendors"}],
                    governance={"privacy_confirmation": {"confirmed": True}},
                    persona_archetypes=[{"persona_archetype_id": "ap", "display_name": "Provider"}],
                    context_strata=[{"context_stratum_id": "cx", "dimensions": [
                        {"name": "market", "value": "regional", "status": "observed"}]}],
                    grounded_context_profiles=[
                        {"grounded_profile_id": "provider", "persona_archetype_id": "ap",
                         "context_stratum_id": "cx", "segment_id": "vendors",
                         "profile_snapshot": {"role_context": "Supplier", "private_admin": "omit-me"}},
                    ],
                )
                path = self.folder / "saved-audience-panel.json"
                gm.write_json(path, panel)
                zipped = self.folder / "panel.zip"
                with zipfile.ZipFile(zipped, "w") as archive:
                    archive.write(path, "panel/saved-audience-panel.json")
                    archive.writestr("../ignore.txt", "never extracted")
                for source in (path, zipped):
                    profiles = gm.source_profiles(
                        ROSTER, source, {"vendors": "different_group", "provider": "partners_or_regulators"},
                    )
                    self.assertEqual(len(profiles), 4)
                    imported = profiles[-1]
                    self.assertEqual(imported["group"], "partners_or_regulators")
                    self.assertIn("regional", imported["profile"])
                    self.assertNotIn("omit-me", imported["profile"])
                self.assertFalse((self.folder.parent / "ignore.txt").exists())

    def test_statement_deltas_and_flags_count_distinct_stakeholders(self):
        report = complete(gm.initialize(BRIEF, ROSTER["profiles"], "pulse"))
        generic, specific = report["variants"]
        self.assertEqual(generic["response_delta_pp"], 0)
        self.assertEqual(specific["response_delta_pp"], -100)
        self.assertEqual(specific["second_wave_delta_pp"], 100)
        self.assertEqual(specific["flags"], [])
        self.assertEqual(generic["flags"][0]["line"], "We are aware")
        self.assertEqual(generic["flags"][0]["count"], 3)
        self.assertEqual(generic["questions"][0]["press_count"], 1)
        self.assertTrue(generic["questions"][0]["answers_to_prepare"])
        self.assertEqual(report["baseline"]["pile_on_angles"][0]["count"], 3)

    def test_private_response_only_paired_with_its_visible_cohort(self):
        brief = deepcopy(BRIEF)
        brief["statements"][0]["audience"] = ["employees_internal"]
        state = gm.initialize(brief, ROSTER["profiles"], "pulse")
        gm.ingest(state, fixture_rows(gm.stage_packets(state)))
        packets = gm.stage_packets(state)
        self.assertEqual([bool(packet["statement"]) for packet in packets[:3]], [False, False, True])
        self.assertFalse(any(p["can_share_publicly"] for p in packets[:3]))
        gm.ingest(state, fixture_rows(packets))
        next_packets = gm.stage_packets(state)
        self.assertFalse(any(p["ripple"] for p in next_packets[:3]))
        gm.ingest(state, fixture_rows(next_packets))
        report = gm.aggregate(state)
        branch = report["variants"][0]
        self.assertEqual(branch["baseline"]["respondents"], 1)
        self.assertEqual(branch["response"]["respondents"], 1)
        self.assertEqual(len(branch["flags"]), 1)
        self.assertEqual(branch["flags"][0]["count"], 1)

    def test_rejects_incomplete_stale_duplicate_and_invalid_quote_without_mutation(self):
        state = gm.initialize(BRIEF, ROSTER["profiles"], "pulse")
        first = fixture_rows(gm.stage_packets(state))
        for rows in (first[:-1], first + first[:1]):
            with self.assertRaises(ValueError):
                gm.ingest(state, rows)
            self.assertEqual(state["completed_stage"], 0)
        gm.ingest(state, first)
        with self.assertRaisesRegex(ValueError, "unexpected"):
            gm.ingest(state, first)
        second = fixture_rows(gm.stage_packets(state))
        second[0]["flags"][0]["line"] = "This quote was never in the draft"
        with self.assertRaisesRegex(ValueError, "exact visible draft quote"):
            gm.ingest(state, second)
        self.assertEqual(state["completed_stage"], 1)
        self.assertEqual(len(state["ledgers"]["p0001"]), 1)

    def test_stale_writer_lock_error_names_path_and_recovery_steps(self):
        lock = Path(str(self.state) + ".lock")
        lock.touch()
        proc = self.init_native()
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn(str(lock), proc.stderr)
        self.assertIn("ps -ax -o pid,command", proc.stderr)
        self.assertIn("no Crisis Simulator process", proc.stderr)
        self.assertIn("before removing the stale lock file", proc.stderr)
        self.assertTrue(lock.exists())

    def test_cli_errors_keep_state_intact(self):
        self.assertEqual(self.native("stage-packets", "--output", self.out).returncode, 1)
        self.assertEqual(self.init_native().returncode, 0)
        before = self.state.read_bytes()
        self.assertEqual(self.init_native().returncode, 1)
        self.assertEqual(self.native("stage-packets", "--output", self.state).returncode, 1)
        self.assertEqual(self.native("ingest", "--reactions", self.roster).returncode, 1)
        self.assertEqual(self.state.read_bytes(), before)
        self.assertEqual(self.cli("crisis_game_master.py").returncode, 2)
        lock = self.folder / "world.json.lock"
        lock.touch()
        result = self.native("ingest", "--reactions", self.roster)
        self.assertEqual(result.returncode, 1)
        self.assertIn("writer lock", result.stderr)
        self.assertTrue(lock.exists())


class ModelBase(abc.ABC):
    @abc.abstractmethod
    def sample_choice(self, *args, **kwargs):
        pass

    @abc.abstractmethod
    def sample_text(self, *args, **kwargs):
        pass


class InvalidResponse(Exception):
    pass


LANGUAGE_MODEL = SimpleNamespace(LanguageModel=ModelBase, InvalidResponseError=InvalidResponse)


SUBSCRIPTION_CLI = r"""
import json
import sys
import time

provider, mode, trace, scripts, cli_model = sys.argv[1:]
sys.path.insert(0, scripts)
from run_concordia_crisis import dry_reaction

def send(**value):
    print(json.dumps(value), flush=True)

def react(text):
    if text.endswith("wait"):
        time.sleep(120)
    if text.endswith("exit"):
        sys.exit(9)
    if mode == "invalid-json":
        print("{", flush=True)
        return
    if not text.rstrip().endswith("}"):
        return text.split("\n\n", 1)[1] + " STOP trailing text"
    packet = json.loads(text.rsplit("\n\n", 1)[1])
    if mode == "fail-reaction" and packet["packet_id"].endswith(":3:1:p0001"):
        return "malformed reaction"
    return json.dumps(dry_reaction(packet))

thread = 0
session = 0
for line in sys.stdin:
    request = json.loads(line)
    with open(trace, "a", encoding="utf-8") as log:
        print(json.dumps(request), file=log)
    if provider == "codex":
        method = request["method"]
        params = request.get("params", {})
        if method == "initialized":
            continue
        result = {}
        if method == "account/read":
            result = {"account": None if mode == "signed-out" else {"type": "chatgpt"}}
        if method == "config/read":
            result = {"config": {"mcp_servers": {"sample.server": {"command": "disabled"}}}}
        if method == "thread/start":
            assert params["ephemeral"] is True and params["sandbox"] == "read-only"
            assert params["approvalPolicy"] == "never" and params["environments"] == []
            assert params["dynamicTools"] == []
            assert params["config"]["mcp_servers"] == {"sample.server": {"enabled": False}}
            thread += 1
            result = {"thread": {"id": str(thread), "ephemeral": True}, "approvalPolicy": "never",
                      "model": params.get("model", cli_model),
                      "sandbox": {"type": "readOnly", "networkAccess": False}, "modelProvider": "openai"}
        if method == "mcpServerStatus/list":
            assert params["threadId"] == str(thread)
            status = "connected" if mode == "unsafe" else "disabled"
            result = {"data": [{"runtimeStatus": status, "tools": {}}], "nextCursor": None}
        if method == "turn/start":
            assert params["threadId"] == str(thread) and params["environments"] == []
            assert params["input"][0]["text_elements"] == []
            text = react(params["input"][0]["text"])
            if text is None:
                continue
            current = {"threadId": str(thread), "turnId": "turn"}
            send(method="item/completed", params={
                **current, "item": {"type": "agentMessage", "phase": "commentary", "text": "thinking"},
            })
            send(method="item/completed", params={
                **current, "item": {"type": "agentMessage", "phase": "final_answer", "text": text},
            })
            send(method="turn/completed", params={
                "threadId": str(thread), "turn": {"id": "turn", "status": "completed"},
            })
            result = {"turn": {"id": "turn"}}
        send(id=request["id"], result=result)
    else:
        assert request["type"] == "user" and request["message"]["role"] == "user"
        text = request["message"]["content"][0]["text"]
        if text == "/clear":
            send(type="conversation_reset", session_id=str(session))
            if mode != "reset-failed" or session == 0:
                session += 1
        send(type="system", subtype="init", session_id=str(session), mcp_servers=[], model=cli_model,
             tools=["Bash"] if mode == "unsafe" else [],
             apiKeySource="user" if mode == "api-key" else "none")
        result = "" if text == "/clear" else react(text)
        if result is not None:
            send(type="result", subtype="success", is_error=False, result=result, session_id=str(session))
"""


class ConcordiaTests(FileCase):
    def test_cli_dry_run_dependency_free_and_same_schema(self):
        args = self.concordia_args()
        proc = self.cli("run_concordia_crisis.py", *args, "--dry-run", "--provider", "anthropic")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        report = gm.read_json(self.out)
        native = complete(gm.initialize(BRIEF, ROSTER["profiles"], "pulse"))
        self.assertEqual(report.keys(), native.keys())
        self.assertEqual(report["variants"][0].keys(), native["variants"][0].keys())
        self.assertEqual(report["engine"], gm.ENGINE_CONCORDIA)
        self.assertTrue(report["dry_run"])
        self.assertTrue(report["variants"][0]["public_ripple"])
        self.assertEqual(json.loads(proc.stderr)["planned_provider_text_calls"], 0)
        self.assertIn("Dry-run fixture", renderer.render(report))

    def test_plan_only_reports_cost_bound_and_no_output(self):
        proc = self.cli("run_concordia_crisis.py", *self.concordia_args(),
                        "--provider", "openai", "--plan-only")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stderr)["planned_provider_text_calls"], 15)
        self.assertEqual(json.loads(proc.stderr)["maximum_provider_embedding_calls"], 126)
        self.assertFalse(self.out.exists())

    def test_dependency_error_and_usage_exit_codes(self):
        original_import = __import__

        def import_without_concordia(name, *args, **kwargs):
            if name.startswith("concordia."):
                raise ModuleNotFoundError("concordia")
            return original_import(name, *args, **kwargs)

        errors = io.StringIO()
        with patch("builtins.__import__", side_effect=import_without_concordia), redirect_stderr(errors):
            self.assertEqual(concordia.main([*self.concordia_args(), "--provider", "openai"]), 1)
        self.assertIn("pip install -r requirements-concordia.txt", errors.getvalue())
        self.assertFalse(self.out.exists())
        self.assertEqual(self.cli("run_concordia_crisis.py", *self.concordia_args()).returncode, 2)

    def test_embedder_factories_with_mock_numpy_and_provider_clients(self):
        stub_numpy = SimpleNamespace(asarray=lambda vector, dtype: tuple(vector), float32="float32")
        with patch.dict(sys.modules, {"numpy": stub_numpy}):
            client = Mock()
            client.models.embed_content.return_value = SimpleNamespace(
                embeddings=[SimpleNamespace(values=[1.0, 2.0])])
            client.embeddings.create.return_value = SimpleNamespace(
                data=[SimpleNamespace(embedding=[1.0, 2.0])])
            client.embed.return_value = SimpleNamespace(embeddings=[[1.0, 2.0]])
            for provider in ("gemini", "openai", "ollama"):
                self.assertEqual(concordia.embedder_factory(provider, client, "stub")("message"), (1.0, 2.0))
            client.models.embed_content.assert_called_once_with(model="stub", contents="message")
            client.embeddings.create.assert_called_once_with(model="stub", input="message")
            client.embed.assert_called_once_with(model="stub", input="message")
            for provider in ("anthropic", *concordia.SUBSCRIPTION_MODELS):
                vector = concordia.embedder_factory(provider)("pending checkout")
                self.assertEqual(len(vector), 256)
                self.assertAlmostEqual(sum(value ** 2 for value in vector), 1)
                self.assertEqual(concordia.embedder_factory(provider)("pending checkout"), vector)

    def subscription_cli(self, trace, mode=lambda: "ok"):
        launch = subprocess.Popen
        children = []

        def start(argv, **kwargs):
            cli_model = argv[argv.index("--model") + 1] if "--model" in argv else "fixture-default"
            proc = launch(
                [sys.executable, "-u", "-c", SUBSCRIPTION_CLI, argv[0], mode(),
                 str(trace), str(SCRIPTS), cli_model],
                **kwargs,
            )
            children.append((proc, argv, kwargs["env"], Path(kwargs["cwd"])))
            return proc

        return patch.object(concordia.subprocess, "Popen", side_effect=start), children

    def assert_subscription_closed(self, children):
        for child, _, _, cwd in children:
            self.assertIsNotNone(child.poll())
            self.assertTrue(child.stdin.closed)
            self.assertTrue(child.stdout.closed)
            self.assertFalse(cwd.exists())

    def test_subscription_protocol_reuses_one_child_for_concurrent_isolated_calls(self):
        for provider in concordia.SUBSCRIPTION_MODELS:
            with self.subTest(provider=provider):
                trace = self.folder / provider
                launcher, children = self.subscription_cli(trace)
                model = concordia.provider_model(LANGUAGE_MODEL, provider, None, "override")
                self.assertIsInstance(model, ModelBase)
                with launcher, patch.dict(concordia.os.environ, {
                    "OPENAI_API_KEY": "test", "CODEX_API_KEY": "test",
                    "ANTHROPIC_API_KEY": "test", "CLAUDE_CODE_USE_BEDROCK": "1",
                }):
                    try:
                        with ThreadPoolExecutor(2) as workers:
                            replies = list(workers.map(
                                lambda value: model.sample_text(value, max_tokens=15, terminators=(" STOP",)),
                                ["first", "/model unsafe"],
                            ))
                        self.assertEqual(replies, ["first", "/model unsafe"])
                        self.assertEqual(len(children), 1)
                        self.assertIsNone(children[0][0].poll())
                    finally:
                        model.close()
                model.close()
                self.assert_subscription_closed(children)
                with self.assertRaisesRegex(concordia.SubscriptionError, "closed"):
                    model.sample_text("closed")
                _, argv, env, _ = children[0]
                frames = [json.loads(line) for line in trace.read_text().splitlines()]
                if provider == "codex-subscription":
                    self.assertNotIn("OPENAI_API_KEY", env)
                    self.assertNotIn("CODEX_API_KEY", env)
                    for feature in ("shell_tool", "unified_exec", "plugins", "hooks", "apps", "computer_use"):
                        self.assertIn(feature, argv)
                    self.assertEqual([frame["method"] for frame in frames], [
                        "initialize", "initialized", "account/read", "config/read",
                        "thread/start", "mcpServerStatus/list", "turn/start", "thread/unsubscribe",
                        "thread/start", "mcpServerStatus/list", "turn/start", "thread/unsubscribe",
                    ])
                    for frame in (frames[4], frames[8]):
                        self.assertEqual(frame["params"]["model"], "override")
                    self.assertEqual([frames[i]["params"]["threadId"] for i in (6, 10)], ["1", "2"])
                else:
                    self.assertNotIn("ANTHROPIC_API_KEY", env)
                    self.assertNotIn("CLAUDE_CODE_USE_BEDROCK", env)
                    self.assertEqual(argv[argv.index("--tools") + 1], "")
                    self.assertEqual(argv[argv.index("--model") + 1], "override")
                    self.assertEqual(json.loads(argv[argv.index("--mcp-config") + 1]), {"mcpServers": {}})
                    for flag in ("--strict-mcp-config", "--restricted", "--safe-mode",
                                 "--no-session-persistence", "--no-chrome"):
                        self.assertIn(flag, argv)
                    prompts = [f["message"]["content"][0]["text"] for f in frames]
                    self.assertEqual(prompts[::2], ["/clear"] * 2)
                    self.assertTrue(all(prompt.startswith("Keep your response") for prompt in prompts[1::2]))

    def test_subscription_start_failure_is_actionable_and_does_not_leak_workspace(self):
        for provider, binary in (("codex-subscription", "codex"), ("claude-subscription", "claude")):
            with self.subTest(provider=provider):
                model = concordia.provider_model(LANGUAGE_MODEL, provider, None, None)
                with patch.object(concordia.subprocess, "Popen", side_effect=FileNotFoundError) as popen:
                    with self.assertRaisesRegex(concordia.SubscriptionError, f"Could not start {binary}"):
                        model.sample_text("first")
                self.assertFalse(Path(popen.call_args.kwargs["cwd"]).exists())
                model.close()

    def test_subscription_recovers_from_exit_timeout_and_invalid_framing(self):
        for provider in concordia.SUBSCRIPTION_MODELS:
            with self.subTest(provider=provider):
                modes = iter(["ok", "ok", "invalid-json", "ok"])
                launcher, children = self.subscription_cli(self.folder / provider, lambda: next(modes))
                model = concordia.provider_model(LANGUAGE_MODEL, provider, None, None)
                with launcher:
                    try:
                        with self.assertRaisesRegex(concordia.SubscriptionError, "exited"):
                            model.sample_text("exit")
                        self.assert_subscription_closed(children)
                        self.assertEqual(model.sample_text("warm", terminators=(" STOP",)), "warm")
                        with self.assertRaises(TimeoutError):
                            model.sample_text("wait", timeout=0.2)
                        self.assert_subscription_closed(children)
                        with self.assertRaisesRegex(concordia.SubscriptionError, "invalid JSON"):
                            model.sample_text("malformed")
                        self.assert_subscription_closed(children)
                        self.assertEqual(model.sample_text("recovered", terminators=(" STOP",)), "recovered")
                    finally:
                        model.close()
                self.assertEqual(len(children), 4)
                self.assert_subscription_closed(children)

    def test_subscription_refuses_unverified_safety_authentication_and_session_reset(self):
        cases = {
            "codex-subscription": [("unsafe", "MCP"), ("signed-out", "codex login")],
            "claude-subscription": [("unsafe", "text-only"), ("api-key", "text-only"),
                                    ("reset-failed", "fresh conversation")],
        }
        for provider, entries in cases.items():
            for mode, error in entries:
                with self.subTest(provider=provider, mode=mode):
                    trace = self.folder / f"{provider}-{mode}"
                    launcher, children = self.subscription_cli(trace, lambda: mode)
                    model = concordia.provider_model(LANGUAGE_MODEL, provider, None, None)
                    with launcher:
                        try:
                            if mode == "reset-failed":
                                model.sample_text("first")
                            with self.assertRaisesRegex(concordia.SubscriptionError, error):
                                model.sample_text("UNSAFE_PAYLOAD")
                        finally:
                            model.close()
                    self.assertNotIn("UNSAFE_PAYLOAD", trace.read_text())
                    self.assert_subscription_closed(children)

    def test_subscription_plan_and_dry_run_skip_cli_and_dependencies(self):
        for provider in concordia.SUBSCRIPTION_MODELS:
            with (self.subTest(provider=provider), patch.object(concordia, "load_concordia") as load,
                  patch.object(concordia.subprocess, "Popen") as spawn, redirect_stderr(io.StringIO()) as stderr):
                args = [*self.concordia_args(), "--provider", provider]
                self.assertEqual(concordia.main([*args, "--plan-only"]), 0)
                plan = json.loads(stderr.getvalue())
                self.assertEqual(plan["planned_provider_text_calls"], 15)
                self.assertEqual(plan["maximum_provider_embedding_calls"], 0)
                self.assertFalse(self.out.exists())
                self.assertEqual(concordia.main([*args, "--dry-run"]), 0)
                self.assertTrue(gm.read_json(self.out)["dry_run"])
                self.out.unlink()
                load.assert_not_called()
                spawn.assert_not_called()

    def test_subscription_resume_matches_settings_and_skips_accepted_packets(self):
        for provider in concordia.SUBSCRIPTION_MODELS:
            with self.subTest(provider=provider):
                mode = "fail-reaction"
                trace = self.folder / provider
                launcher, children = self.subscription_cli(trace, lambda: mode)
                args = [*self.concordia_args(), "--provider", provider]
                checkpoint = self.out.with_name(self.out.name + ".checkpoint.json")
                clock = SimpleNamespace(monotonic=concordia.time.monotonic, sleep=Mock())
                with (launcher, patch.object(concordia, "load_concordia", return_value=self.concordia_modules()),
                      patch.object(concordia, "embedder_factory", return_value=concordia.hashing_vector),
                      patch.object(concordia, "time", clock), redirect_stderr(io.StringIO()) as stderr):
                    self.assertEqual(concordia.main(args), 1, stderr.getvalue())
                    self.assertEqual([call.args[0] for call in clock.sleep.call_args_list], [0.5, 1.0])
                    saved = gm.read_json(checkpoint)
                    self.assertEqual(saved["state"]["completed_stage"], 2)
                    self.assertEqual(saved["resolved_model"], "fixture-default")
                    self.assertEqual(len(children), 1)
                    self.assert_subscription_closed(children)
                    self.assertEqual(concordia.main([*args, "--model", "changed", "--resume"]), 1)
                    self.assertIn("Checkpoint does not match", stderr.getvalue())
                    self.assertEqual(len(children), 1)
                    line_count = len(trace.read_text().splitlines())
                    mode = "ok"
                    self.assertEqual(concordia.main([*args, "--resume"]), 0, stderr.getvalue())
                self.assertEqual(len(children), 2)
                self.assert_subscription_closed(children)
                resumed = trace.read_text().splitlines()[line_count:]
                self.assertEqual(sum("Keep your response" in frame for frame in resumed), 1)
                if provider == "codex-subscription":
                    [thread_start] = [frame for line in resumed
                                      if (frame := json.loads(line)).get("method") == "thread/start"]
                    self.assertEqual(thread_start["params"]["model"], "fixture-default")
                else:
                    argv = children[-1][1]
                    self.assertEqual(argv[argv.index("--model") + 1], "fixture-default")
                self.assertFalse(checkpoint.exists())
                self.assertEqual(sum(entry["respondents"] for entry in gm.read_json(self.out)["timeline"]), 15)
                self.out.unlink()

    def test_anthropic_contract(self):
        client = Mock()
        client.messages.create.return_value = SimpleNamespace(content=[
            SimpleNamespace(type="text", text="first"),
            SimpleNamespace(type="thinking"),
            SimpleNamespace(type="text", text=" section STOP rest"),
        ])
        model = concordia.anthropic_adapter(LANGUAGE_MODEL)(client, "anthropic-stub")
        self.assertIsInstance(model, ModelBase)
        self.assertEqual(model.sample_text("prompt", max_tokens=22, terminators=(" STOP",), timeout=12),
                         "first section")
        request = client.messages.create.call_args.kwargs
        self.assertEqual(request["model"], "anthropic-stub")
        self.assertEqual(request["stop_sequences"], [" STOP"])
        self.assertEqual(request["max_tokens"], 22)
        self.assertEqual(request["timeout"], 12)
        with patch.object(model, "sample_text", side_effect=["explain", "2"]):
            self.assertEqual(model.sample_choice("pick", ["left", "right"], seed=8),
                             (1, "right", {"attempts": 2}))
        with patch.object(model, "sample_text", return_value="100"):
            with self.assertRaises(InvalidResponse):
                model.sample_choice("pick", ["left", "right"])

    def test_text_adapters_for_gemini_openai_and_ollama(self):
        class Config(SimpleNamespace):
            pass

        genai = SimpleNamespace(types=SimpleNamespace(
            GenerateContentConfig=Config, HttpOptions=Config, ThinkingConfig=Config,
        ))
        client = Mock()
        client.models.generate_content.return_value = SimpleNamespace(text="text END omitted")
        client.chat.completions.create.return_value = SimpleNamespace(choices=[
            SimpleNamespace(message=SimpleNamespace(content="text END omitted")),
        ])
        client.chat.return_value = SimpleNamespace(message=SimpleNamespace(content="text END omitted"))
        with patch.dict(sys.modules, {"google": SimpleNamespace(genai=genai), "google.genai": genai}):
            for provider, name in [("gemini", "gemini-2.5-flash"), ("openai", "gpt-4.1-mini"),
                                   ("ollama", "llama3.1")]:
                model = concordia.provider_model(LANGUAGE_MODEL, provider, client, name)
                self.assertIsInstance(model, ModelBase)
                self.assertEqual(model.sample_text("prompt", terminators=(" END",), seed=7), "text")
        self.assertEqual(client.models.generate_content.call_args.kwargs["config"].thinking_config.thinking_budget, 0)
        self.assertEqual(client.chat.completions.create.call_args.kwargs["seed"], 7)
        self.assertEqual(client.chat.call_args.kwargs["options"]["seed"], 7)

    def concordia_modules(self):
        class FakeEntity:
            pass

        output_type = SimpleNamespace(**{name: name for name in (
            "NEXT_ACTING", "NEXT_ACTION_SPEC", "MAKE_OBSERVATION", "TERMINATE", "RESOLVE"
        )})
        types = SimpleNamespace(
            Entity=FakeEntity, EntityWithLogging=FakeEntity, OutputType=output_type,
            BINARY_OPTIONS={"negative": "No"}, free_action_spec=lambda **kw: SimpleNamespace(**kw),
        )
        engine = SimpleNamespace(action_spec_to_string=lambda spec: spec.call_to_action)

        class SimulatedConcordia:
            def __init__(self, call_to_make_observation):
                self.call_to_make_observation = call_to_make_observation

            def run_loop(self, *, game_masters, entities, max_steps, log):
                master = game_masters[0]
                actor_order = master.act(SimpleNamespace(output_type="NEXT_ACTING"))
                assert actor_order.split(",") == [seat.name for seat in entities]
                assert self.call_to_make_observation == "{name}"
                assert max_steps == 1
                for seat in entities:
                    spec = SimpleNamespace(output_type="MAKE_OBSERVATION", call_to_action=seat.name)
                    seat.observe(master.act(spec))
                    seat.act(types.free_action_spec(call_to_action="React"))
                log.append({f"Entity [{seat.name}]": seat.get_last_log() for seat in entities})

        return (engine, SimpleNamespace(Simultaneous=SimulatedConcordia), types, LANGUAGE_MODEL)

    def test_concordia_log_conversion_and_partial_failure(self):
        modules = self.concordia_modules()
        model = Mock()

        def react(prompt, **kwargs):
            packet = json.loads(prompt.rsplit("\n\n", 1)[1])
            return json.dumps(concordia.dry_reaction(packet))

        model.sample_text.side_effect = react
        state = gm.initialize(BRIEF, ROSTER["profiles"], "pulse", engine=gm.ENGINE_CONCORDIA)
        report = concordia.execute(
            state, modules=modules, model=model, embed=concordia.hashing_vector, batch_size=2,
        )
        self.assertEqual(report["engine"], gm.ENGINE_CONCORDIA)
        self.assertFalse(report["dry_run"])
        self.assertEqual(model.sample_text.call_count, 15)

        model.sample_text.side_effect = RuntimeError("secret from provider")
        state = gm.initialize(BRIEF, ROSTER["profiles"], "pulse")
        with patch.object(concordia.time, "sleep"):
            with self.assertRaisesRegex(RuntimeError, r"p0001: provider call failed \(RuntimeError\)"):
                concordia.execute(state, modules=modules, model=model, embed=None)
        self.assertEqual(state["completed_stage"], 0)

    def test_concordia_resumes_after_stage_three_provider_failure_without_replaying_calls(self):
        modules = self.concordia_modules()
        model = Mock()
        calls = Counter()
        successful = set()
        failed = set()

        def react(prompt, *, max_tokens, temperature):
            self.assertEqual(max_tokens, 4096)
            self.assertIsNone(temperature)
            packet = json.loads(prompt.rsplit("\n\n", 1)[1])
            packet_id = packet["packet_id"]
            calls[packet_id] += 1
            if packet["stage"] == 1 and not successful and calls[packet_id] == 1:
                return 'not a JSON object'
            if packet["stage"] == 3 and not failed:
                failed.add(packet_id)
            if packet_id in failed:
                raise TimeoutError("temporary provider failure")
            successful.add(packet_id)
            return json.dumps(concordia.dry_reaction(packet))

        model.sample_text.side_effect = react
        checkpoint_path = self.out.with_name(self.out.name + ".checkpoint.json")
        args = [*self.concordia_args(), "--provider", "openai", "--max-tokens", "4096", "--temperature", "none"]
        stderr = io.StringIO()
        with (patch.object(concordia, "load_concordia", return_value=modules),
              patch.object(concordia, "provider_client"), patch.object(concordia, "provider_model", return_value=model),
              patch.object(concordia, "embedder_factory", return_value=concordia.hashing_vector),
              patch.object(concordia.time, "sleep") as sleep, redirect_stderr(stderr)):
            self.assertEqual(concordia.main(args), 1)
            failed_id = next(iter(failed))
            self.assertEqual(calls[failed_id], concordia.PROVIDER_ATTEMPTS)
            self.assertEqual([call.args[0] for call in sleep.call_args_list], [0.5, 0.5, 1.0])
            saved = gm.read_json(checkpoint_path)
            self.assertEqual(saved["state"]["completed_stage"], 2)
            self.assertEqual([len(rows) for rows in saved["state"]["rounds"]], [3, 6])
            self.assertEqual(len(saved["pending"]), 5)
            self.assertTrue(all(":3:" in packet_id for packet_id in saved["pending"]))
            self.assertFalse(self.out.exists())
            before_resume = {key: calls[key] for key in successful}

            def recovered(prompt, **kwargs):
                packet = json.loads(prompt.rsplit("\n\n", 1)[1])
                calls[packet["packet_id"]] += 1
                return json.dumps(concordia.dry_reaction(packet))

            model.sample_text.side_effect = recovered
            self.assertEqual(concordia.main([*args, "--resume"]), 0, stderr.getvalue())
        self.assertEqual({key: calls[key] for key in before_resume}, before_resume)
        self.assertEqual(calls[failed_id], concordia.PROVIDER_ATTEMPTS + 1)
        self.assertFalse(checkpoint_path.exists())
        report = gm.read_json(self.out)
        self.assertEqual(report["engine"], gm.ENGINE_CONCORDIA)
        self.assertEqual(sum(row["respondents"] for row in report["timeline"]), 15)

    def test_concordia_keeps_checkpoint_on_export_failure_and_removes_it_after_success(self):
        checkpoint = self.out.with_name(self.out.name + ".checkpoint.json")
        args = [*self.concordia_args(), "--dry-run"]
        original_write = gm.write_json

        def fail_report(path, data):
            if Path(path) == self.out.resolve():
                raise OSError("simulated report write failure")
            return original_write(path, data)

        with patch.object(gm, "write_json", side_effect=fail_report), redirect_stderr(io.StringIO()):
            self.assertEqual(concordia.main(args), 1)
        self.assertFalse(self.out.exists())
        self.assertEqual(gm.read_json(checkpoint)["state"]["completed_stage"], 3)
        with redirect_stderr(io.StringIO()):
            self.assertEqual(concordia.main([*args, "--resume"]), 0)
            self.assertTrue(self.out.exists())
            self.assertFalse(checkpoint.exists())
            self.assertEqual(concordia.main(args), 0)
        self.assertFalse(checkpoint.exists())

    def test_openai_thinking_mode_omits_optional_sampling_fields(self):
        client = Mock()
        client.chat.completions.create.return_value = SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="response"))],
        )
        model = concordia.provider_model(LANGUAGE_MODEL, "openai", client, "thinking-model")
        self.assertEqual(model.sample_text("prompt", temperature=None, max_tokens=8192), "response")
        request = client.chat.completions.create.call_args.kwargs
        self.assertEqual(request["max_completion_tokens"], 8192)
        self.assertFalse({"temperature", "top_p", "seed"} & request.keys())


class ReportTests(FileCase):
    def test_report_key_shows_full_incident_and_drafts_with_exact_highlights(self):
        brief = deepcopy(BRIEF)
        brief["public_incident"] += "\n\nOrders remain in carts until checkout returns."
        brief["statements"][0]["text"] += "\n\nPlease check back at 12:30 for the full timeline."
        state = gm.initialize(brief, ROSTER["profiles"], "pulse")
        for stage in (1, 2, 3):
            packets = gm.stage_packets(state)
            rows = fixture_rows(packets)
            if stage == 2:
                for packet, row in zip(packets, rows):
                    if packet["statement"]["text"] == brief["statements"][0]["text"]:
                        row["flags"] = [{
                            "line": "We are aware", "kind": "screenshot_dunk",
                            "reason": "There is no concrete next step in the opening.",
                        }]
            gm.ingest(state, rows)
        report = gm.aggregate(state)
        self.assertEqual(report["public_incident"], brief["public_incident"])
        self.assertEqual([row["text"] for row in report["variants"]],
                         [draft["text"] for draft in brief["statements"]])
        body = renderer.render(report)
        for label in ("How to read this report", "3 rehearsal stages", "Baseline vs. after response (%)",
                      "Screenshot-dunk flags", brief["public_incident"]):
            self.assertIn(label, body)
        showdown = body.split('<section id="statements">')[1].split("</section>")[0]
        expected = brief["statements"][0]["text"].replace("We are aware", "<mark>We are aware</mark>")
        self.assertIn(expected, showdown)
        self.assertIn(brief["statements"][1]["text"], showdown)
        self.assertIn("There is no concrete next step in the opening.", showdown)
        self.assertIn("0 risky phrases flagged for screenshot-dunk backlash in this draft.", showdown)
        self.assertEqual(renderer.mark_phrases('<a> & <a>', [{"line": "<a>"}, {"line": "a> &"}]),
                         '<mark>&lt;a&gt; &amp;</mark> <mark>&lt;a&gt;</mark>')

    def test_individual_responses_include_filter_fields_and_full_reaction_records(self):
        profiles = deepcopy(ROSTER["profiles"])
        profiles[1]["name"] = "Reporter <desk>"
        state = gm.initialize(BRIEF, profiles, "pulse")
        full_quote = "I'd ask who owns the repair.\n\nI'd also ask when customers can retry & get a receipt."
        for stage in (1, 2, 3):
            packets = gm.stage_packets(state)
            rows = fixture_rows(packets)
            if stage == 2:
                rows[1]["rationale"] = full_quote
                rows[1]["headline"] = "Checkout still down"
            gm.ingest(state, rows)
        report = gm.aggregate(state)
        self.assertEqual(len(report["reactions"]), 15)
        self.assertEqual(report["reactions"][4], {**state["rounds"][1][1], "display_name": "Reporter <desk>"})
        body = renderer.render(report)
        self.assertIn('<a href="#individual-responses">Individual Responses</a>', body)
        cards = body.split('<section id="individual-responses">')[1].split("</section>")[0]
        self.assertEqual(cards.count('class="card response-card"'), 15)
        for field in ("response-stage", "response-group", "response-draft", "response-search"):
            self.assertIn(f'id="{field}"', cards)
        for stage, name in enumerate(renderer.STAGE_LABELS, 1):
            self.assertIn(f'<option value="{stage}">Stage {stage} · {name}</option>', cards)
        self.assertIn('data-stage="2" data-group="skeptical_journalists" data-draft="A"', cards)
        self.assertIn('data-stage="3" data-group="skeptical_journalists" data-draft="B"', cards)
        self.assertIn("Reporter &lt;desk&gt;", cards)
        self.assertIn(f'<blockquote class="verbatim">{renderer.h(full_quote)}</blockquote>', cards)
        self.assertIn("Checkout still down", cards)
        self.assertIn("We are aware? What is the next step?", cards)
        self.assertIn("<q>We are aware</q>", cards)
        self.assertIn("Changed from baseline (Negative · Escalate publicly)", cards)

    def test_public_post_labels_match_explicit_sharing_and_omit_duplicate_text(self):
        report = complete(gm.initialize(BRIEF, ROSTER["profiles"], "pulse"))
        row = dict(report["reactions"][0], quote_post="I would tell colleagues to check their receipts.")
        labels = {None: "Incident baseline"}
        for share in (False, None, True):
            with self.subTest(share=share):
                row["share_publicly"] = share
                card = renderer.response_card(row, {}, labels)
                label = "Public post" if share is True else "Potential public post"
                self.assertIn(f"<strong>{label}</strong>", card)
                self.assertNotIn(f'<strong>{"Potential public post" if share else "Public post"}</strong>', card)
        row["quote_post"] = row["rationale"]
        self.assertNotIn("public post", renderer.response_card(row, {}, labels).lower())

    def test_legacy_reports_allow_alternate_or_missing_draft_and_reaction_fields(self):
        report = complete(gm.initialize(BRIEF, ROSTER["profiles"], "pulse"))
        report.pop("reactions")
        draft = report["variants"][0]
        draft.pop("text")
        for field in ("body", "text", "statement"):
            with self.subTest(field=field):
                draft[field] = "We are aware. Historical text."
                self.assertIn("<mark>We are aware</mark>. Historical text.", renderer.render(report))
                draft.pop(field)
        body = renderer.render(report)
        self.assertIn("This saved report has no draft text.", body)
        self.assertIn("This saved report has no individual stakeholder responses.", body)

    def test_report_html_cli_escaping_and_offline_assets(self):
        class HTMLAudit(HTMLParser):
            def __init__(self):
                super().__init__()
                self.tags = []
                self.resources = []
                self.ids = []
                self.downloads = []

            def handle_starttag(self, tag, attrs):
                attrs = dict(attrs)
                self.tags.append(tag)
                self.ids.extend([attrs["id"]] if "id" in attrs else [])
                self.resources.extend(v for k, v in attrs.items() if k in ("href", "src"))
                self.downloads.extend([attrs["download"]] if "download" in attrs else [])

        attack_literal = '<img src=x onerror="oops"> & \'quoted\''
        brief = deepcopy(BRIEF)
        brief["title"] = attack_literal
        brief["statements"][0]["label"] = "</script><script>oops</script>"
        report = complete(gm.initialize(brief, ROSTER["profiles"], "pulse"))
        gm.write_json(self.out, report)
        html = self.folder / "report.html"
        proc = self.cli("render_crisis_report.py", "--input", self.out, "--output", html)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        body = html.read_text(encoding="utf-8")
        self.assertIn("&lt;img src=x onerror=&quot;oops&quot;&gt;", body)
        self.assertNotIn(attack_literal, body)
        self.assertIn("&lt;/script&gt;&lt;script&gt;oops&lt;/script&gt;", body)
        self.assertEqual(body.count(gm.REMINDER), 1)
        self.assertIn("data:font/woff2;base64,", body)
        self.assertIn("--line-strong: #93b4ff", body)
        self.assertNotIn(gm.ENGINE_NATIVE, body)
        self.assertIn("Second wave vs. After response", body)
        self.assertIn('details class="report-key"', body)
        audit = HTMLAudit()
        audit.feed(body)
        self.assertEqual(audit.tags.count("script"), 1)
        self.assertNotIn("img", audit.tags)
        self.assertTrue(all(link.startswith(("#", "data:")) for link in audit.resources))
        self.assertIn("stakeholder-filter", audit.ids)
        self.assertTrue({tab for tab, _ in renderer.TABS}.issubset(audit.ids))
        self.assertEqual(audit.downloads, ["crisis-run.json", "stakeholder-matrix.csv"])

    def test_offline_report_embeds_shared_fonts_and_open_font_licenses(self):
        import base64
        import soundingroom_chrome as soundingroom

        report = renderer.render(complete(gm.initialize(BRIEF, ROSTER["profiles"], "pulse")))
        self.assertEqual(soundingroom.ASSETS, ROOT / "skills/ask-the-panel/assets")
        for stem, license_name in (
            ("public-sans", "Public-Sans-OFL.txt"),
            ("dm-serif-display", "DM-Serif-Display-OFL.txt"),
        ):
            data = (soundingroom.ASSETS / f"{stem}.woff2").read_bytes()
            self.assertIn("data:font/woff2;base64," + base64.b64encode(data).decode("ascii"), report)
            license_text = (soundingroom.ASSETS / license_name).read_text(encoding="utf-8")
            self.assertIn(license_text, report)

    def test_renderer_rejects_invalid_schema_and_same_input_output(self):
        gm.write_json(self.out, {"schema_version": "other"})
        html = self.folder / "report.html"
        fail = self.cli("render_crisis_report.py", "--input", self.out, "--output", html)
        self.assertEqual(fail.returncode, 1)
        self.assertFalse(html.exists())
        fail = self.cli("render_crisis_report.py", "--input", self.out, "--output", self.out)
        self.assertEqual(fail.returncode, 1)
        self.assertEqual(gm.read_json(self.out)["schema_version"], "other")


if __name__ == "__main__":
    unittest.main()
