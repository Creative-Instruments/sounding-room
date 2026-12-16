# Moderator protocol

## Prepare the session

Use the decision to define one stance target across the whole run. Each guide topic should investigate a different part of that decision, such as comprehension, day-to-day fit, or evidence required. Preserve supplied wording in the tested guide and quote the actual stimulus. If a supplied question is leading, retain it in the guide and use a neutral spoken probe.

A saved panel is a source for profiles and boundaries. Respect the allowed and excluded uses, privacy confirmation, evidence limits, and claims boundary from the plan. Choose a named profile if the user asks for a particular interviewee. The default group roster covers available segments before filling additional seats. A panel with too few profiles needs another panel or an explicitly provisional audience. For provisional profiles, differentiate work constraints and responsibilities without inventing protected or personal traits. Dispositions describe floor behavior and never imply a stance.

A round is one moderator question or probe plus up to one invitation per participant. Round 1 of each topic invites everyone, using the planner’s recommended opener. Later rounds may invite a subset to explore a contested point or hear from someone who has spoken less. Stop after the question has enough contrast for the decision or the round cap is reached. The maximum participant-call budget is seats × topics × rounds, plus one blind baseline call per seat. Allow one repair attempt for an invalid payload before explaining that the session is incomplete.

## Phase 0 · Blind and lock

Dispatch [the Round 0 prompt](../agents/round0-precommitment-prompt.md) once per seat in a fresh context. Each call receives only the selected profile, allowed audience context, stance target, guide, and stimulus. Omit other identities, reactions, suggested stances, speaking cues, and the outside decision maker’s preferred outcome. The controller collects every baseline and runs `seal-baselines` before any room dialogue. Never reuse a prior round’s transcript or baseline for a new session.

The lock is a separately written record that the CLI refuses to replace. A hash check detects file or plan drift when reading it. Blindness requires isolated calls at collection time. A local checksum cannot establish what context the host used.

## Discussion

1. Ask the moderator for a neutral opening question or follow-up based on the guide, public history, and neutral invitation cue. Keep private labels and the reason for scheduling with the controller. For an interview, follow the respondent’s example or trade-off and omit peer interaction.
2. Append the round and its question to the local discussion file. Run `guide` using its topic and round; the tool returns the recommended seat, floor ledger, and the public history up through that question. Use the recommended opening voice. For subsequent invitations, use the recommendation unless an earlier public answer gives a specific reason to take another eligible voice.
3. Give [the participant prompt](../agents/participant-turn-prompt.md) only that profile and disposition, its own sealed baseline and own private turn history, the current question, stance target, stimulus, and public history so far. Generate one turn in a fresh participant context. A pass goes into the log and gives the floor back. Never publish another participant’s baseline, private reaction, inferred stance labels, or pressure cue into participant context.
4. Keep the public question neutral even if the controller notices suppression. Ask for a concrete example, a condition for proceeding, or a different interpretation. Never ask anyone to reach consensus. If a participant changes their public position, ask what specific new point changed it where the budget allows. Keep the original response and record any follow-up as a new turn.
5. Close the topic within its cap and continue with the next topic. Validate the completed log and generate the debrief from the locked baseline and accepted turns. If a final public shift cannot be attributed to documented evidence or social pressure with retained dissonance, preserve the log, report the attribution problem, and do not invent an explanation.

## Research basis and reporting scope

- Think-Before-Speak separates internal evaluation, intention to speak, and public expression. This workflow applies that distinction to brief, fictional persona reactions and explicit passes. [Think-Before-Speak](https://arxiv.org/abs/2606.03137)
- The private probes in *Believed but Not Said* show why a public transcript alone can miss shifts in either direction. Record the final private stance as well as the public one. [Believed but Not Said](https://arxiv.org/abs/2610.22138)
- The SIGDIAL paper studies sycophancy propagation and peer priors in factual discussion. Here, floor rotation, explicit permission to dissent, and evidence tracing are design choices. The cited experiment did not test this product or validate its metrics. [Too Polite to Disagree](https://aclanthology.org/2026.sigdial-1.56/)
- TinyTroupe provides the design precedent for a bounded world and output extraction from dialogue. The local workflow implements the boundary and extraction with standard-library Python. [TinyWorld](https://github.com/microsoft/TinyTroupe#tinyworld), [ResultsExtractor](https://microsoft.github.io/TinyTroupe/api/tinytroupe/extraction/index.html)

The first two links are preprints. Report the simulated observations as hypotheses for human research. Aggregate rates are descriptive checks for this one discussion. The role-played private reaction is authored dialogue about the persona’s stated concern.
