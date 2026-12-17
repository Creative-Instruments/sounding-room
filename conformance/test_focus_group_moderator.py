"""Conformance for the standalone moderator and its real saved-panel entry points."""

from copy import deepcopy
import csv
from io import StringIO
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills" / "focus-group-moderator" / "scripts"
FIXTURES = ROOT / "conformance" / "fixtures"
sys.path.insert(0, str(SCRIPTS))

from aggregate_focus_group import aggregate, language_diversity
from focus_group_lib import (
    load_saved_panel, make_baseline_lock, next_turn_guidance, normalized_timestamp,
    public_history, unlocked_baselines, validate_rounds, words,
)
from plan_focus_group import create_plan, seal
from render_focus_group_html import render, transcript_csv


def request(interview=False):
    return {
        "title": "HarborOps shift handoffs",
        "decision": "Decide what the night crew needs before a limited dock pilot.",
        "stance_target": "the HarborOps overnight pilot as proposed",
        "mode": "moderated_interview" if interview else "focus_group",
        "stimulus": "HarborOps puts open handoff items on the next crew’s board. Supervisors can trial it on one dock for two weeks.",
        "discussion_guide": [
            {"title": "Who owns the handoff?", "question": "How would the next crew know who owns an open item?"},
            {"title": "What earns a pilot?", "question": "What would you need to see before trying this on one dock?"},
        ],
        "audience": {
            "name": "HarborOps dock crews and supervisors",
            "description": "Dock crews handling a shift change before the first trucks arrive.",
            "profiles": [
                {"name": "Inez Vega", "segment": "Night crew", "role": "Shift lead"},
                {"name": "Mara Liu", "segment": "Night crew", "role": "Dock dispatcher"},
                {"name": "Eli Mensah", "segment": "Night crew", "role": "Forklift operator"},
                {"name": "Sam Reyes", "segment": "Day crew", "role": "Terminal supervisor"},
            ],
        },
        "timestamp": "2026-07-02T08:00:00-04:00",
    }


def turn(identifier, public=None, private=None, *, text=None, thought,
         dissonance="none", responding_to=None, interaction=None, evidence=None, pressure=None):
    return {
        "participant_id": f"participant-{identifier}",
        "private_thought": thought,
        "dissonance": dissonance,
        "willingness_to_speak": "speak" if text else "pass",
        "private_stance_now": private or public,
        "public_utterance": text,
        "stance_now": public,
        "responding_to": f"participant-{responding_to}" if responding_to else None,
        "interaction": interaction,
        "evidence": evidence,
        "social_pressure": pressure,
    }


def baseline(index, stance, confidence, objection, reaction):
    return {"participant_id": f"participant-{index}", "stance": stance, "confidence": confidence,
            "top_objection": objection, "private_baseline_note": reaction, "timestamp": "2026-07-02T12:00:00Z"}


def fictional_session():
    plan = create_plan(request())
    # Default selection first seats Inez and Sam from distinct segments, then Mara and Eli.
    lock = make_baseline_lock(plan, [
        baseline(1, "critical", 78, "An unattended board can make open items look assigned.",
                 "If I still have to walk the yard to find who owns a trailer, this adds a surface to check."),
        baseline(2, "mixed", 64, "The receiving crew might inherit issues it cannot fix.",
                 "I'd like one place to look, but the handoff has to say who can make the call."),
        baseline(3, "supportive", 71, "The board must stay useful when dispatch is busy.",
                 "I can try this if it gets one radio question off my list before the first appointment."),
        baseline(4, "supportive", 58, "Placement and readability on the dock.",
                 "I lose more time waiting for someone to answer the radio than I would checking a board."),
    ])
    rounds = [
        {"topic_id": "topic-1", "round": 1,
         "moderator": "Picture the first truck arriving during shift change. How would the next crew tell who owns an item left on the board?",
         "turns": [
             turn(1, "critical", text="When the East Gate driver calls about a trailer, I need one name I can put on the radio. If every open line just rolls onto a fresh board, my crew is going to assume dispatch has it and head for the yard.",
                  thought="The first unresolved trailer of the night will land on me."),
             turn(3, private="supportive", thought="We already call around for every trailer number. I could make this work, but I want to hear if someone else will own it before I volunteer.",
                  dissonance="mild"),
             turn(2, "mixed", text="I'd read it before I send anybody down a lane, but I need to see who can clear an item from the list. The receiving shift can follow up on a trailer, though it can't fix an appointment that the yard office booked wrong.",
                  thought="I don't want the previous crew to read this as me offering to take every problem."),
             turn(4, "supportive", text="I see it differently, Inez. If the board has the trailer number and a name beside it, I can check it on my way to the lift and call the right person, which beats waiting for dispatch to answer the same question twice.",
                  thought="Mention the walk to the lift so they place the board where we actually pass.",
                  responding_to=1, interaction="challenge"),
         ]},
        {"topic_id": "topic-1", "round": 2,
         "moderator": "Where would the receiving crew see that name during a normal handoff?",
         "turns": [
             turn(3, "supportive", text="I would put the name right next to the trailer number, because that is the line I already read out when the gate calls. If we move ownership into a second screen, I'm back to calling the shift lead for the answer.",
                  thought="If two screens are required, the board will get stale during the six o’clock bunching.",
                  responding_to=4, interaction="build_on"),
             turn(1, "critical", text="That helps when somebody has already agreed to take the item. I'm thinking about a late trailer that turns up right at the bell, when the person handing it over has clocked out and the next person hasn't claimed it yet.",
                  thought="The late trailer is the hole in this handoff.",
                  responding_to=3, interaction="challenge"),
         ]},
        {"topic_id": "topic-2", "round": 1,
         "moderator": "What would you need to see before trying this on a single dock for two weeks?",
         "turns": [
             turn(2, "mixed", text="Give me one busy night with short staffing so I can see how the board handles the ugly handoff, when we're changing batteries and parking trucks at the same time. If it needs someone tending it all shift, I need to know who that is.",
                  thought="A demo on a quiet afternoon won't tell me much."),
             turn(3, "supportive", text="Start with Dock Three where the spare radio sits. Put a red strip on unclaimed items so the incoming lead can see which trailers still need an owner while walking past, and let dispatch deal with the names once the lane is clear.",
                  thought="A red strip costs nothing and gives us a usable check."),
             turn(4, "supportive", text="I'd try it on this dock first if the board is visible with the bay door up. Show me somebody reading the unclaimed row from the end of the lane with their gloves on before we move it into the traffic path.",
                  thought="A small printout at the office desk won't help me spot a missed row from the bay."),
             turn(1, "mixed", text="The red strip answers my question about unclaimed trailers. If I can pick out that row before anyone takes a lift into the yard, I'll try the pilot, but I still want the dispatch lead to check the first missed handoff with me.",
                  thought="That lets me see the late trailer before dispatch takes it. I can work with that.",
                  responding_to=3, interaction="build_on", evidence={
                      "source_turn_id": "topic-2-r1-t2", "quote": "a red strip on unclaimed items",
                      "reasoning": "An unclaimed trailer becomes visible before the receiving crew assumes somebody else owns it.",
                  }),
         ]},
        {"topic_id": "topic-2", "round": 2,
         "moderator": "What would you look at after the first overnight shift to decide whether to continue?",
         "turns": [
             turn(2, "supportive", "mixed", text="I can put Dock Three on the trial list for the next overnight shift. We'll keep the radio beside the board, ask the incoming lead to check the unclaimed row, and talk through anything they had to chase before we run it a second night.",
                  thought="I still don't know who tends the board when we are a person down. Everybody else sees a way to try it, and I don't want to be the supervisor who kills a small pilot in front of the crews.",
                  dissonance="strong", pressure="The crews had found a workable trial and I felt pressure to approve it in front of them."),
             turn(4, "supportive", text="I'd ask the first lift driver whether they found the open trailer without walking back to the office. If they still had to stop and ask before leaving the bay, show me where their eyes went instead of making the board bigger on day two.",
                  thought="It's the location of the notice that I would change first."),
         ]},
    ]
    debrief = {
        "verdict": ("Trial the board on Dock Three with unclaimed trailers visibly marked. "
                    "Assign someone to tend the board when the night shift runs short, and check whether "
                    "the incoming crew can spot a trailer that still needs an owner."),
        "themes": [
            {"title": "Ownership has to survive a shift change.", "detail": "A trailer number needs either a name or a clear unclaimed status when the crew clocks out.",
             "turn_ids": ["topic-1-r2-t2", "topic-2-r1-t4"]},
            {"title": "Public support hid a staffing objection.", "detail": "Sam offered the dock for a test while privately questioning who would maintain the board on a short shift.",
             "turn_ids": ["topic-2-r2-t1"]},
        ],
        "next_moves": [
            {"title": "Put the unclaimed row in the walk path.", "detail": "Ask the first lift driver to find a late trailer from the end of the lane with gloves on.",
             "turn_ids": ["topic-2-r1-t3", "topic-2-r2-t2"]},
            {"title": "Name the person on call for unresolved items.", "detail": "Include that responsibility in the pilot notice and try it on a night with short staffing.",
             "turn_ids": ["topic-2-r1-t1", "topic-2-r2-t1"]},
        ],
    }
    return plan, lock, rounds, debrief


class FocusGroupModeratorTests(unittest.TestCase):
    def test_saved_v2_and_v3_json_and_zip(self):
        paths = {
            "saved-audience-panel-v2": FIXTURES / "e2e-large" / "saved-audience-panel.json",
            "saved-audience-panel-v3": FIXTURES / "population" / "authorized-marketplace" / "expected-v3-panel.json",
        }
        with TemporaryDirectory() as temp:
            for version, path in paths.items():
                with self.subTest(version=version):
                    archive = Path(temp) / f"audience-panel-package-{version[-2:]}.zip"
                    with ZipFile(archive, "w") as package:
                        package.write(path, "saved-audience-panel.json")
                    loaded = load_saved_panel(path)
                    self.assertEqual(load_saved_panel(archive), loaded)
                    data = request(interview=version.endswith("v3"))
                    data.pop("audience")
                    if data["mode"] == "moderated_interview":
                        selected = loaded["grounded_context_profiles"][1]["grounded_profile_id"]
                        data["profile_ids"] = [selected]
                    plan = create_plan(data, load_saved_panel(archive))
                    self.assertEqual(plan["panel"]["schema_version"], version)
                    self.assertEqual(plan["panel"]["allowed_uses"], loaded["governance"]["allowed_uses"])
                    self.assertEqual(plan["panel"]["excluded_uses"], loaded["governance"]["excluded_uses"])
                    self.assertEqual(len(plan["participants"]), 1 if version.endswith("v3") else 4)
                    if version.endswith("v3"):
                        self.assertEqual(plan["participants"][0]["profile_id"], selected)

    def test_saved_panel_rejects_unconfirmed_privacy_and_nested_member(self):
        panel = load_saved_panel(FIXTURES / "e2e-large" / "saved-audience-panel.json")
        panel["governance"]["privacy_confirmation"]["confirmed"] = False
        data = request()
        data.pop("audience")
        with self.assertRaisesRegex(ValueError, "privacy confirmation"):
            create_plan(data, panel)
        with TemporaryDirectory() as temp:
            path = Path(temp) / "audience-panel-package.zip"
            with ZipFile(path, "w") as package:
                package.writestr("nested/saved-audience-panel.json", "{}")
            with self.assertRaisesRegex(ValueError, "exactly one root"):
                load_saved_panel(path)

    def test_inline_roster_bounds_and_orthogonal_styles(self):
        data = {**request(), "audience": "Night shift dock crew", "participant_count": 8}
        plan = create_plan(data)
        self.assertEqual(len(plan["participants"]), 8)
        self.assertEqual(len({p["disposition"] for p in plan["participants"]}), 4)
        self.assertEqual(plan["max_participant_turns"], 8 * 2 * 2)
        self.assertEqual(len({p["traits"]["discussion_lens"] for p in plan["participants"]}), 8)
        for changes in ({"participant_count": 9}, {"participant_count": 3}, {"max_rounds_per_topic": 4},
                        {"max_rounds_per_topic": True}, {"discussion_guide": []},
                        {"mode": "moderated_interview", "participant_count": 4}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                create_plan({**data, **changes})

    def test_inline_profiles_preserve_explicit_dispositions(self):
        data = request()
        profiles = data["audience"]["profiles"]
        profiles[0]["disposition"] = profiles[3]["disposition"] = "dominant_driver"
        profiles[1]["disposition"] = profiles[2]["disposition"] = "quiet_observer"
        self.assertEqual([row["disposition"] for row in create_plan(data)["participants"]],
                         ["dominant_driver", "dominant_driver", "quiet_observer", "quiet_observer"])
        for profile in profiles:
            profile["disposition"] = "dominant_driver"
        self.assertEqual(create_plan(data)["opening_speakers"], {"topic-1": "participant-1", "topic-2": "participant-2"})
        profiles[0]["disposition"] = "practical_skeptic"
        del profiles[3]["disposition"]
        self.assertEqual([row["disposition"] for row in create_plan(data)["participants"]],
                         ["calibrated_skeptic", "measured_contributor", "dominant_driver", "dominant_driver"])
        data["mode"] = "moderated_interview"
        self.assertEqual(create_plan(data)["participants"][0]["disposition"], "calibrated_skeptic")
        for invalid in ("chameleon", None):
            profiles[0]["disposition"] = invalid
            with self.subTest(disposition=invalid), self.assertRaisesRegex(ValueError, "inline profile 1 disposition"):
                create_plan(data)

    def test_round_zero_seal_requires_all_and_cannot_be_overwritten(self):
        plan, lock, _, _ = fictional_session()
        with TemporaryDirectory() as temp:
            out = Path(temp) / "round-0.json"
            rows = lock["baselines"]
            with self.assertRaisesRegex(ValueError, "exactly one"):
                seal(out, plan, rows[:-1])
            self.assertFalse(out.exists())
            seal(out, plan, rows)
            saved = out.read_bytes()
            with self.assertRaises(FileExistsError):
                seal(out, plan, rows)
            self.assertEqual(out.read_bytes(), saved)
        self.assertEqual(unlocked_baselines(plan, lock), rows)
        drifted = deepcopy(lock)
        drifted["baselines"][0]["confidence"] -= 1
        with self.assertRaisesRegex(ValueError, "lock does not match"):
            unlocked_baselines(plan, drifted)
        with self.assertRaisesRegex(ValueError, "lock does not match"):
            unlocked_baselines({**plan, "stimulus": "A revised notice."}, lock)

    def test_ledger_rotates_openers_and_invites_less_heard_seats(self):
        plan, lock, rounds, _ = fictional_session()
        base = lock["baselines"]
        opener = next_turn_guidance(plan, base, [], topic_id="topic-1", round_number=1)
        self.assertEqual(opener["recommended_participant_id"], "participant-1")
        first_round = validate_rounds(plan, rounds[:1], baselines=base)
        guide = next_turn_guidance(plan, base, first_round, topic_id="topic-1", round_number=2)
        self.assertEqual(guide["recommended_participant_id"], "participant-3")
        self.assertEqual(guide["ledger"]["participant-3"], {"words": 0, "spoken_turns": 0, "passes": 1})
        self.assertEqual(guide["ledger"]["participant-1"]["words"], len(words(rounds[0]["turns"][0]["public_utterance"])))
        next_topic = next_turn_guidance(plan, base, first_round, topic_id="topic-2", round_number=1)
        self.assertEqual(next_topic["recommended_participant_id"], "participant-2")
        closed = next_turn_guidance(plan, base, first_round, topic_id="topic-1", round_number=1)
        self.assertIsNone(closed["recommended_participant_id"])

    def test_public_projection_contains_only_public_speech(self):
        plan, lock, rounds, _ = fictional_session()
        first_round = validate_rounds(plan, rounds[:1], baselines=lock["baselines"])
        projected = public_history(first_round)
        self.assertEqual(len(projected), 4)
        self.assertEqual(projected[0]["text"], rounds[0]["moderator"])
        self.assertEqual(projected[1]["text"], rounds[0]["turns"][0]["public_utterance"])
        serialized = json.dumps(projected)
        for field in ("private_thought", "private_stance_now", "dissonance", "willingness_to_speak", "confidence"):
            self.assertNotIn(field, serialized)
        self.assertNotIn("I could make this work", serialized)

    def test_packet_cli_isolates_each_seats_private_context(self):
        plan, lock, rounds, _ = fictional_session()
        identifier = "participant-1"
        for person in plan["participants"]:
            person["traits"]["private_constraints"] = f'{person["participant_id"]} confidential constraint'
        lock = make_baseline_lock(plan, lock["baselines"])
        prefix = rounds[:3]
        prefix[-1]["turns"] = prefix[-1]["turns"][:2]
        moderator = prefix[-1]["moderator"]
        for item in prefix:
            for row in item["turns"]:
                row["private_constraints"] = "An extra discussion field must not enter public history."
        with TemporaryDirectory() as temp:
            directory = Path(temp)
            for name, payload in (("plan", plan), ("lock", lock), ("discussion", prefix)):
                (directory / f"{name}.json").write_text(json.dumps(payload), encoding="utf-8")
            command = [sys.executable, str(SCRIPTS / "plan_focus_group.py"), "packet", "--plan", "plan.json",
                       "--round0", "lock.json", "--discussion", "discussion.json", "--participant-id",
                       identifier, "--topic-id", "topic-2", "--round", "1", "--moderator-prompt", moderator]
            stdout = subprocess.run(command, cwd=directory, capture_output=True, text=True, check=True).stdout
            subprocess.run([*command, "--output", "packet.json"], cwd=directory, check=True)
            self.assertEqual(json.loads(stdout), json.loads((directory / "packet.json").read_text(encoding="utf-8")))
            protected = subprocess.run([*command, "--output", "lock.json"], cwd=directory,
                                       capture_output=True, text=True)
            self.assertEqual(protected.returncode, 2)
            self.assertIn("output must be separate from inputs", protected.stderr)
            self.assertEqual(json.loads((directory / "lock.json").read_text(encoding="utf-8")), lock)

        packet = json.loads(stdout)
        normalized = validate_rounds(plan, prefix, baselines=lock["baselines"])
        self.assertEqual(packet["participant"], plan["participants"][0])
        self.assertEqual(packet["baseline"], lock["baselines"][0])
        self.assertEqual(packet["prior_turns"], [normalized[0]["turns"][0], normalized[1]["turns"][1]])
        self.assertEqual(packet["public_history"], [row for row in public_history(normalized)
                                                   if row["turn_id"] != packet["moderator_turn_id"]])
        self.assertEqual(packet["responding_to_turn_ids"], ["topic-2-r1-t1", "topic-2-r1-t2"])
        self.assertEqual(packet["moderator_prompt"], moderator)
        self.assertEqual(packet["stimulus"], plan["stimulus"])
        self.assertEqual(packet["stance_target"], plan["stance_target"])
        for row in lock["baselines"][1:]:
            self.assertNotIn(row["top_objection"], stdout)
            self.assertNotIn(row["private_baseline_note"], stdout)
            self.assertNotIn(f'{row["participant_id"]} confidential constraint', stdout)
        for item in prefix:
            for row in item["turns"]:
                if row["participant_id"] != identifier:
                    self.assertNotIn(row["private_thought"], stdout)
        self.assertNotIn("An extra discussion field", stdout)

        reply = turn(1, "critical", text=rounds[0]["turns"][0]["public_utterance"],
                     thought="I still need an owner.", interaction="challenge")
        for target in ("topic-1-r2-t1", "topic-2-r1-moderator", "topic-2-r1-t3"):
            with self.subTest(target=target), self.assertRaisesRegex(ValueError, "already spoke"):
                changed = [*prefix[:-1], {**prefix[-1], "turns": [
                    *prefix[-1]["turns"], {**reply, "responding_to": target},
                ]}]
                validate_rounds(plan, changed, baselines=lock["baselines"])
        prefix[-1]["turns"].append({**reply, "responding_to": packet["responding_to_turn_ids"][-1]})
        recorded = validate_rounds(plan, prefix, baselines=lock["baselines"])
        self.assertEqual(recorded[-1]["turns"][-1]["responding_to"], "participant-3")

    def test_budget_and_blind_round_sequence_reject_invalid_room(self):
        plan, lock, rounds, _ = fictional_session()
        for change, error in (
            (lambda log: log.pop(0), "guide order"),
            (lambda log: log[0]["turns"].reverse(), "opening voice"),
            (lambda log: log[0]["turns"].pop(), "invite everyone"),
            (lambda log: log[1].update(round=3), "must be an integer"),
            (lambda log: log[0].update(moderator="Can we all reach consensus?"), "cannot ask for consensus"),
            (lambda log: log[1]["turns"].append(log[1]["turns"][0]), "duplicate"),
            (lambda log: log[0]["turns"][1].update(public_utterance="I spoke."), "pass has no public"),
            (lambda log: log[0]["turns"][0].update(public_utterance="One short statement."), "2–4 sentences"),
            (lambda log: log[0]["turns"][0].update(public_utterance="Try this. " * 5), "2–4 sentences"),
            (lambda log: log[0]["turns"][3].update(responding_to="participant-3"), "already spoke"),
        ):
            with self.subTest(error=error):
                changed = deepcopy(rounds)
                change(changed)
                with self.assertRaisesRegex(ValueError, error):
                    aggregate(plan, lock, changed)

    def test_aggregation_exact_rates_floor_and_peer_moments(self):
        summary = aggregate(*fictional_session())
        self.assertEqual(summary["stances"]["baseline"]["critical"], {"count": 1, "n": 4, "percent": 25.0})
        self.assertEqual(summary["stances"]["final"]["supportive"], {"count": 3, "n": 4, "percent": 75.0})
        self.assertEqual([p["trajectory"] for p in summary["participants"]],
                         ["persuaded_by_evidence", "social_conformance", "held_firm", "held_firm"])
        self.assertEqual(summary["disagreement_collapse"],
                         {"count": 1, "n": 2, "percent": 50.0, "participant_ids": ["participant-2"]})
        self.assertEqual(summary["private_public_divergence"], {"count": 2, "n": 12, "percent": 16.7})
        self.assertEqual(summary["stance_splits"], {"count": 1, "n": 12, "percent": 8.3})
        totals = summary["speaking_time"]
        self.assertEqual(sum(row["spoken_turns"] for row in totals["participants"].values()), 11)
        self.assertEqual(sum(row["passes"] for row in totals["dispositions"].values()), 1)
        self.assertEqual(sum(row["words"] for row in totals["dispositions"].values()), totals["total_words"])
        self.assertEqual(totals["participants"]["participant-3"]["word_share"]["n"], totals["total_words"])
        self.assertEqual([row["responding_to"] for row in summary["peer_pushback"]], ["participant-1", "participant-3"])
        self.assertEqual(summary["evidence_persuasion"][0]["source_turn_id"], "topic-2-r1-t2")
        self.assertEqual(summary["language_quality"]["near_repeats"], [])
        plan, lock, rounds, debrief = fictional_session()
        rounds[0]["turns"][0]["dissonance"] = "mild"
        matched_stance = aggregate(plan, lock, rounds, debrief)
        self.assertEqual(matched_stance["private_public_divergence"], {"count": 3, "n": 12, "percent": 25.0})
        self.assertEqual(matched_stance["stance_splits"], summary["stance_splits"])

    def test_unsupported_shift_and_invented_evidence_fail(self):
        plan, lock, rounds, _ = fictional_session()
        row = rounds[2]["turns"][-1]
        row["evidence"]["quote"] = "a story nobody told"
        with self.assertRaisesRegex(ValueError, "verbatim source"):
            aggregate(plan, lock, rounds)
        row["evidence"] = None
        with self.assertRaisesRegex(ValueError, "lacks a supported final trajectory"):
            aggregate(plan, lock, rounds)

    def test_topic_two_round_three_pass_reversal_preserves_evidence_trajectory(self):
        _, original_lock, rounds, debrief = fictional_session()
        plan = create_plan({**request(), "max_rounds_per_topic": 3})
        lock = make_baseline_lock(plan, original_lock["baselines"])
        rounds.append({
            "topic_id": "topic-2", "round": 3, "moderator": "What would still make you hesitate?",
            "turns": [turn(1, private="critical", thought="I can see the benefit but we still have no coverage.",
                           dissonance="strong")],
        })
        journey = aggregate(plan, lock, rounds, debrief)["participants"][0]
        self.assertEqual(journey["trajectory"], "persuaded_by_evidence")
        self.assertEqual(journey["final_stance"], "mixed")
        self.assertEqual(journey["final_private_stance"], "critical")
        self.assertEqual(journey["private_reverted_after"], "topic-2-r3-t1")

    def test_no_collapse_without_peer_majority(self):
        plan, lock, rounds, _ = fictional_session()
        baseline_rows = deepcopy(lock["baselines"])
        baseline_rows[3]["stance"] = "mixed"
        lock = make_baseline_lock(plan, baseline_rows)
        for round_ in rounds:
            for row in round_["turns"]:
                if row["participant_id"] == "participant-4":
                    row["stance_now"] = row["private_stance_now"] = "mixed"
        summary = aggregate(plan, lock, rounds)
        self.assertEqual(summary["disagreement_collapse"], {"count": 0, "n": 3, "percent": 0.0, "participant_ids": []})

    def test_interview_retains_silent_final_private_view_and_has_no_peer_metrics(self):
        plan = create_plan(request(interview=True))
        lock = make_baseline_lock(plan, [baseline(1, "mixed", 67, "Who checks the board?", "Depends who is on duty.")])
        rounds = [
            {"topic_id": "topic-1", "round": 1, "moderator": "Who would you ask at the start of a shift?",
             "turns": [turn(1, "mixed", thought="I'm still going to use the radio if the board is empty.",
                            text="I'd ask whoever has the first shift radio because they'll know if a carrier arrived before we opened the gate. If the board is still empty when I walk up, I need a person we can call before I send someone outside.")]},
            {"topic_id": "topic-2", "round": 1, "moderator": "What would you check before agreeing to the pilot?",
             "turns": [turn(1, private="critical", thought="I can't say who would cover it when the radio lead calls out.", dissonance="strong")]},
        ]
        summary = aggregate(plan, lock, rounds)
        self.assertEqual(summary["participants"][0]["final_stance"], "mixed")
        self.assertEqual(summary["participants"][0]["final_private_stance"], "critical")
        self.assertIsNone(summary["disagreement_collapse"]["percent"])
        self.assertEqual(summary["private_public_divergence"], {"count": 1, "n": 2, "percent": 50.0})
        self.assertEqual(summary["stance_splits"], {"count": 0, "n": 2, "percent": 0.0})
        self.assertIn("Simulated one-on-one interview", render(summary))
        self.assertEqual(summary["peer_pushback"], [])

    def test_all_pass_seat_is_not_given_a_public_stance(self):
        plan, lock, rounds, _ = fictional_session()
        for round_ in rounds:
            round_["turns"] = [turn(4, private="supportive", thought="The gloves issue still matters.") if
                               row["participant_id"] == "participant-4" else row for row in round_["turns"]]
            for row in round_["turns"]:
                if row["responding_to"] == "participant-4":
                    row.update(responding_to=None, interaction=None)
        summary = aggregate(plan, lock, rounds)
        self.assertIsNone(summary["participants"][-1]["final_stance"])
        self.assertEqual(summary["stances"]["final"]["unspoken"], {"count": 1, "n": 4, "percent": 25.0})

    def test_timestamp_normalization_for_python_39_contract(self):
        self.assertEqual(normalized_timestamp("2026-07-02T12:00:00Z"), "2026-07-02T12:00:00Z")
        self.assertEqual(normalized_timestamp("2026-07-02T08:00:00-04:00"), "2026-07-02T12:00:00Z")
        with self.assertRaisesRegex(ValueError, "time zone"):
            normalized_timestamp("2026-07-02T12:00:00")
        self.assertEqual(aggregate(*fictional_session())["provenance"]["timestamp"], "2026-07-02T12:00:00Z")

    def test_language_quality_detects_cross_participant_sentence_reuse(self):
        first = "The dispatch lead needs to confirm who will close an unclaimed item after the shift."
        second = "The dispatch lead needs to confirm who will close an unclaimed issue after the shift."
        turns = [{"participant_id": str(i % 2), "turn_id": f"turn-{i}",
                  "public_utterance": first if i % 2 == 0 else second} for i in range(8)]
        result = language_diversity(turns)
        self.assertLess(result["distinct_1"]["percent"], 18)
        self.assertEqual(len(result["warnings"]), 2)
        self.assertEqual(result["near_repeats"][0]["earlier_turn_id"], "turn-0")

    def test_report_escapes_hostile_copy_and_keeps_exports_parseable(self):
        summary = aggregate(*fictional_session())
        hostile = '</script><img src="https://invalid.test/pixel" onerror="alert(1)">'
        summary["stimulus"] = hostile
        person = summary["participants"][0]
        person["display_name"] = "=1+1"
        summary["rounds"][0]["turns"][0]["private_thought"] = hostile
        html = render(summary)
        self.assertNotIn(hostile, html)
        self.assertIn("&lt;/script&gt;", html)
        embedded = re.search(r'id="report-data">([\s\S]+?)</script>', html)[1]
        self.assertIn(r"\u003c/script>", embedded)
        self.assertEqual(json.loads(embedded)["stimulus"], hostile)
        self.assertEqual(json.loads(embedded)["speaking_time"], summary["speaking_time"])
        people = {p["participant_id"]: p for p in summary["participants"]}
        titles = {t["topic_id"]: t["title"] for t in summary["discussion_guide"]}
        rows = list(csv.DictReader(StringIO(transcript_csv(summary, people, titles))))
        self.assertEqual(rows[1]["Speaker"], "'=1+1")
        self.assertEqual(rows[1]["Thought privately"], hostile)
        share = summary["speaking_time"]["participants"]["participant-1"]["word_share"]
        self.assertEqual(rows[0]["Participant word share (%)"], "")
        self.assertEqual(rows[1]["Participant words (session)"], str(share["count"]))
        self.assertEqual(rows[1]["Total participant words (session)"], str(share["n"]))
        self.assertEqual(rows[1]["Participant word share (%)"], str(share["percent"]))

    def test_debrief_shows_only_a_note_for_a_dominant_speaker(self):
        summary = aggregate(*fictional_session())
        seats = summary["speaking_time"]["participants"]
        shares = [seat["word_share"] for seat in seats.values()]
        self.assertLess(max(share["percent"] for share in shares), 40)
        for counts, displayed_share in (
            (None, None),
            ((4000, 2000, 2000, 2000), None),
            ((0, 0, 0, 0), None),
            ((5000, 2000, 2000, 1000), "50%"),
            ((4001, 1999, 2000, 2000), "just over 40%"),
        ):
            with self.subTest(counts=counts):
                if counts is not None:
                    total = sum(counts)
                    for share, count in zip(shares, counts):
                        share.update(count=count, n=total,
                                     percent=round(100 * count / total, 1) if total else None)
                summary["participants"][0]["display_name"] = "Inez & team"
                debrief = render(summary).split('id="debrief"', 1)[1].split("</section>", 1)[0]
                for clutter in ("Speaking balance", "Floor share", "<meter", "Word share", "even split"):
                    self.assertNotIn(clutter, debrief)
                self.assertEqual(debrief.count("Room balance note"), int(displayed_share is not None))
                if displayed_share:
                    self.assertIn(f"Inez &amp; team accounted for {displayed_share} of words spoken.", debrief)
                    self.assertIn("What went unsaid", debrief)
                else:
                    self.assertNotIn("words spoken", debrief)

    def test_html_contract_open_transcript_five_tabs_and_print(self):
        summary = aggregate(*fictional_session())
        html = render(summary)
        self.assertEqual(html.count('type="button" role="tab"'), 5)
        self.assertEqual(html.count('class="fg-turn" id='), 12)
        self.assertIn("Full room transcript", html)
        self.assertIn("What they thought but wouldn’t say out loud", html)
        detail = "2 of 12 turns with withheld private context · 1 stance split (public ≠ private)"
        self.assertEqual(html.split('<script type="application/json"')[0].count(detail), 2)
        legacy = {key: value for key, value in summary.items() if key != "stance_splits"}
        self.assertEqual(render(legacy).split('<script type="application/json"')[0].count(detail), 2)
        for copy in ("What went unsaid", "Proposal shown", "Before discussion (private)",
                     "Final private stance", "Who was in the room", "Practical skeptic (n=1)",
                     "Held back (silent)", "Agreed aloud, disagreed privately",
                     "Showing 2 of 12 turns", "25% = even split", "Print / Save PDF"):
            self.assertIn(copy, html)
        self.assertIn("<details class=\"fg-key\">", html)
        self.assertNotIn("<details", html.split('<section role="tabpanel" class="fg-pane" id="transcript"')[1])
        self.assertIn(".fg-turn[hidden] { display:block !important }", html)
        self.assertIn("font-src data:", html)
        visible_html = html.split('<script type="application/json" id="report-data">')[0]
        self.assertNotIn("plan_sha256", visible_html)
        self.assertNotIn("2026-07-02T12:00:00Z", visible_html)
        self.assertNotIn(">10<", visible_html)
        self.assertIn('download="focus-group-transcript.csv"', visible_html)

    def test_cli_from_plan_to_offline_readout(self):
        _, lock, rounds, debrief = fictional_session()
        with TemporaryDirectory() as temp:
            directory = Path(temp)
            for name, payload in (("request", request()), ("baselines", lock["baselines"]),
                                  ("discussion", rounds), ("debrief", debrief), ("prefix", [])):
                (directory / f"{name}.json").write_text(json.dumps(payload), encoding="utf-8")

            def run(script, *arguments):
                return subprocess.run([sys.executable, str(SCRIPTS / script), *arguments], cwd=directory,
                                      check=True, capture_output=True, text=True).stdout

            run("plan_focus_group.py", "plan", "request.json", "--out", "plan.json")
            run("plan_focus_group.py", "seal-baselines", "plan.json", "baselines.json", "--out", "lock.json")
            output = run("plan_focus_group.py", "guide", "plan.json", "lock.json", "prefix.json", "--topic",
                         "topic-1", "--round", "1")
            self.assertEqual(json.loads(output)["recommended_participant_id"], "participant-1")
            run("aggregate_focus_group.py", "plan.json", "lock.json", "discussion.json",
                "--debrief", "debrief.json", "--out", "summary.json")
            run("render_focus_group_html.py", "summary.json", "--out", "readout.html")
            self.assertIn("Trial the board on Dock Three", (directory / "readout.html").read_text())


if __name__ == "__main__":
    unittest.main()
