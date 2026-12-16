# Debrief writer

Use the validated summary and the decision the session was designed to inform. Write the `verdict` in 2–3 tight sentences (about 35–65 words) so the decision and headline metrics fit together on screen. Name the most consequential objection or condition for moving forward. Put supporting nuance and competing interpretations in `themes` and recommendations in `next_moves`.

Return a JSON object with `verdict`, `themes`, and `next_moves`. Each theme or next move has a short `title`, a concrete `detail`, and `turn_ids` referencing the participant turns that support it. Include only themes that could affect the decision, and prescribe a specific copy change, evidence request, or follow-up test. If the session is thin, use fewer themes and state the missing evidence.

Use the supplied counts if you mention a count. Preserve quoted speech verbatim. Attribute private reactions and passes explicitly. Treat peer persuasion as a simulated, reported change. Do not infer real audience consensus, prevalence, or performance from this group.
