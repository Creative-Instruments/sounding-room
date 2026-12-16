# Ask the Panel JSON contracts

The following JSON Schema uses draft 2020-12. Select an entry in `$defs` for the file or record you are checking. To use it in a validator, add a root `"$ref": "#/$defs/RoundtableRequest"` (or the name you need) to the schema object.

## Files and bindings

- A plan request is a `RoundtableRequest` JSON document. Supply exactly one of its inline `audience` or the CLI’s `--panel` file. A v2 or v3 panel may be standalone JSON or the single root `saved-audience-panel.json` member of an Audience Panel Builder ZIP. The planner projects the canonical panel into an advisory roster. It reads neither companion data nor files outside the canonical member.
- A plan records normalized inputs, roster, and planned jobs. Equivalent JSON and ZIP exports produce the same plan. The plan ID is the SHA-256 of the canonical JSON body before the ID and jobs are added. Each job ID is the plan ID followed by its four-digit minimum ordinal. An interview plan enumerates profiles and has zero roundtable jobs.
- Responses and follow-ups each accept a JSON array, one JSON object, or a `.jsonl` file with one object per nonempty line. A response must match a job in the plan. Its optional signals refer to planned themes, and its ratings cover each planned claim exactly once at the selected scale. Signal quotes must occur verbatim in the reaction or objection. A follow-up must reference the current plan and one of its profiles. When a job ID is supplied, that job must have an accepted response by that profile.
- Summary shares use the number of accepted responses in that view. Shares are null when there are no responses. Consensus requires a strict majority in the same direction. Fault-line variance is half the sum of the unweighted population variances of category shares across responding segments. Numeric claim shares bucket 0–3 as disagree, 4–6 as neutral, and 7–10 as agree. Agreement-scale claims have no numeric mean or median.

## Request example

```json
{
  "question": "What would make you trust this pricing?",
  "content": "A flat USD 99 per workspace per month.",
  "audience": {
    "description": "Small-business teams evaluating billing software.",
    "profiles": [
      {"name": "Finance lead", "segment": "Finance", "role": "Owns budget approval"},
      {"name": "Operations lead", "segment": "Operations", "role": "Owns the rollout"}
    ]
  },
  "preset": "quick",
  "rating_scale": "numeric",
  "claims": [{"claim_id": "predictable", "text": "I could predict my monthly bill."}]
}
```

## Schema

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$defs": {
    "Text": {"type": "string", "pattern": "\\S"},
    "Count": {"type": "integer", "minimum": 0},
    "Share": {"type": ["number", "null"], "minimum": 0, "maximum": 1},
    "Claim": {
      "type": "object",
      "required": ["claim_id", "text"],
      "properties": {"claim_id": {"$ref": "#/$defs/Text"}, "text": {"$ref": "#/$defs/Text"}}
    },
    "Theme": {
      "type": "object",
      "required": ["theme_id", "label"],
      "properties": {"theme_id": {"$ref": "#/$defs/Text"}, "label": {"$ref": "#/$defs/Text"}}
    },
    "SavedPanel": {
      "type": "object",
      "required": ["schema_version", "panel_id", "panel_name", "version", "audience_scope", "segments", "persona_archetypes", "grounded_context_profiles"],
      "properties": {
        "schema_version": {"enum": ["saved-audience-panel-v2", "saved-audience-panel-v3"]},
        "panel_id": {"$ref": "#/$defs/Text"},
        "panel_name": {"$ref": "#/$defs/Text"},
        "version": {"$ref": "#/$defs/Text"},
        "audience_scope": {"type": "object"},
        "claim_boundary": {"type": "string"},
        "governance": {"type": "object"},
        "segments": {"type": "array", "items": {"type": "object", "required": ["segment_id", "name"], "properties": {
          "segment_id": {"$ref": "#/$defs/Text"}, "name": {"$ref": "#/$defs/Text"}
        }}},
        "persona_archetypes": {"type": "array", "items": {"type": "object", "required": ["persona_archetype_id", "segment_id", "display_name"], "properties": {
          "persona_archetype_id": {"$ref": "#/$defs/Text"}, "segment_id": {"$ref": "#/$defs/Text"}, "display_name": {"$ref": "#/$defs/Text"}
        }}},
        "grounded_context_profiles": {"type": "array", "minItems": 1, "items": {"type": "object", "required": ["grounded_profile_id", "segment_id", "persona_archetype_id", "profile_snapshot"], "properties": {
          "grounded_profile_id": {"$ref": "#/$defs/Text"}, "segment_id": {"$ref": "#/$defs/Text"}, "persona_archetype_id": {"$ref": "#/$defs/Text"}, "profile_snapshot": {"type": "object"}
        }}}
      }
    },
    "InlineAudience": {
      "oneOf": [
        {"$ref": "#/$defs/Text"},
        {
          "type": "object",
          "required": ["description"],
          "properties": {
            "description": {"$ref": "#/$defs/Text"},
            "name": {"$ref": "#/$defs/Text"},
            "profiles": {"type": "array", "minItems": 1, "items": {
              "type": "object", "required": ["name"], "properties": {
                "name": {"$ref": "#/$defs/Text"}, "segment": {"$ref": "#/$defs/Text"},
                "role": {"$ref": "#/$defs/Text"}, "traits": {"type": "object"}
              }
            }}
          }
        }
      ]
    },
    "RoundtableRequest": {
      "type": "object",
      "required": ["question"],
      "properties": {
        "question": {"$ref": "#/$defs/Text"},
        "content": {"type": "string"},
        "mode": {"enum": ["roundtable", "interview"], "default": "roundtable"},
        "audience": {"$ref": "#/$defs/InlineAudience"},
        "preset": {"enum": ["pulse", "quick", "standard", "large", "custom"], "default": "pulse"},
        "count": {"type": "integer", "minimum": 1},
        "claims": {"type": "array", "items": {"$ref": "#/$defs/Claim"}},
        "themes": {"type": "array", "items": {"$ref": "#/$defs/Theme"}},
        "rating_scale": {"enum": ["agreement", "numeric"], "default": "agreement"}
      },
      "allOf": [
        {
          "if": {"required": ["preset"], "properties": {"preset": {"const": "custom"}}},
          "then": {"required": ["count"]},
          "else": {"not": {"required": ["count"]}}
        },
        {
          "if": {"required": ["mode"], "properties": {"mode": {"const": "interview"}}},
          "then": {
            "not": {"anyOf": [{"required": ["preset"]}, {"required": ["count"]}]},
            "properties": {"claims": {"maxItems": 0}}
          }
        }
      ]
    },
    "PlannedProfile": {
      "type": "object",
      "required": ["profile_id", "display_name", "segment_id", "segment_name", "traits", "profile_boundary", "context_provenance"],
      "properties": {
        "profile_id": {"$ref": "#/$defs/Text"}, "display_name": {"$ref": "#/$defs/Text"},
        "segment_id": {"$ref": "#/$defs/Text"}, "segment_name": {"$ref": "#/$defs/Text"},
        "segment_description": {"type": "string"}, "traits": {"type": "object"},
        "profile_boundary": {"type": "string"}, "evidence_strength": {"type": ["string", "null"]},
        "evidence_ids": {"type": "array"}, "finding_ids": {"type": "array"},
        "context_provenance": {"type": "array"}
      }
    },
    "Situation": {
      "type": "object",
      "required": ["reading_context", "lens"],
      "properties": {"reading_context": {"$ref": "#/$defs/Text"}, "lens": {"$ref": "#/$defs/Text"}}
    },
    "Job": {
      "type": "object",
      "required": ["job_id", "profile_id", "replicate", "situation"],
      "properties": {
        "job_id": {"$ref": "#/$defs/Text"}, "profile_id": {"$ref": "#/$defs/Text"},
        "replicate": {"type": "integer", "minimum": 1}, "situation": {"$ref": "#/$defs/Situation"}
      }
    },
    "PromptRequest": {
      "type": "object",
      "required": ["question", "content", "claims", "themes", "rating_scale"],
      "properties": {
        "question": {"$ref": "#/$defs/Text"}, "content": {"type": "string"},
        "claims": {"type": "array", "items": {"$ref": "#/$defs/Claim"}},
        "themes": {"type": "array", "items": {"$ref": "#/$defs/Theme"}},
        "rating_scale": {"enum": ["agreement", "numeric"]}
      }
    },
    "Plan": {
      "type": "object",
      "required": ["schema_version", "plan_id", "mode", "preset", "planned_calls", "panel", "profiles", "request", "jobs"],
      "properties": {
        "schema_version": {"const": "ask-the-panel-plan-v1"},
        "plan_id": {"type": "string", "pattern": "^[0-9a-f]{64}$"},
        "mode": {"enum": ["roundtable", "interview"]},
        "preset": {"enum": ["pulse", "quick", "standard", "large", "custom", null]},
        "planned_calls": {"$ref": "#/$defs/Count"},
        "panel": {"type": "object", "required": ["source", "name", "scope", "claim_boundary"], "properties": {
          "source": {"enum": ["saved", "provisional"]}, "name": {"$ref": "#/$defs/Text"},
          "scope": {"type": "object"}, "claim_boundary": {"type": "string"},
          "allowed_uses": {"type": "array"}, "excluded_uses": {"type": "array"}
        }},
        "profiles": {"type": "array", "minItems": 1, "items": {"$ref": "#/$defs/PlannedProfile"}},
        "request": {"$ref": "#/$defs/PromptRequest"},
        "jobs": {"type": "array", "items": {"$ref": "#/$defs/Job"}}
      }
    },
    "Agreement": {"enum": ["agree", "neutral", "disagree"]},
    "Rating": {
      "type": "object",
      "required": ["claim_id", "why"],
      "properties": {
        "claim_id": {"$ref": "#/$defs/Text"}, "why": {"$ref": "#/$defs/Text"},
        "score": {"type": "integer", "minimum": 0, "maximum": 10},
        "agreement": {"$ref": "#/$defs/Agreement"}
      },
      "oneOf": [{"required": ["score"]}, {"required": ["agreement"]}]
    },
    "Signal": {
      "type": "object",
      "required": ["theme_id", "direction", "quote"],
      "properties": {
        "theme_id": {"$ref": "#/$defs/Text"}, "direction": {"enum": ["resonates", "concern"]},
        "quote": {"$ref": "#/$defs/Text"}
      }
    },
    "PanelistResponse": {
      "type": "object",
      "required": ["job_id", "stance", "reaction"],
      "properties": {
        "job_id": {"$ref": "#/$defs/Text"}, "stance": {"enum": ["supportive", "mixed", "critical"]},
        "reaction": {"$ref": "#/$defs/Text"},
        "objection": {"oneOf": [{"$ref": "#/$defs/Text"}, {"type": "null"}]},
        "signals": {"type": "array", "items": {"$ref": "#/$defs/Signal"}},
        "ratings": {"type": "array", "items": {"$ref": "#/$defs/Rating"}}
      }
    },
    "FollowUp": {
      "type": "object",
      "required": ["follow_up_id", "plan_id", "profile_id", "turns"],
      "properties": {
        "follow_up_id": {"$ref": "#/$defs/Text"},
        "plan_id": {"type": "string", "pattern": "^[0-9a-f]{64}$"},
        "profile_id": {"$ref": "#/$defs/Text"},
        "job_id": {"oneOf": [{"$ref": "#/$defs/Text"}, {"type": "null"}]},
        "turns": {"type": "array", "minItems": 1, "items": {
          "type": "object",
          "required": ["question", "answer"],
          "properties": {"question": {"$ref": "#/$defs/Text"}, "answer": {"$ref": "#/$defs/Text"}}
        }}
      }
    },
    "Distribution": {
      "type": "object",
      "required": ["n", "counts", "shares"],
      "properties": {
        "n": {"$ref": "#/$defs/Count"},
        "counts": {"type": "object", "additionalProperties": {"$ref": "#/$defs/Count"}},
        "shares": {"type": "object", "additionalProperties": {"$ref": "#/$defs/Share"}}
      }
    },
    "ClaimDistribution": {
      "allOf": [
        {"$ref": "#/$defs/Claim"}, {"$ref": "#/$defs/Distribution"},
        {"properties": {
          "mean": {"type": ["number", "null"], "minimum": 0, "maximum": 10},
          "median": {"type": ["number", "null"], "minimum": 0, "maximum": 10},
          "score_counts": {"type": "object", "additionalProperties": {"$ref": "#/$defs/Count"}}
        }}
      ]
    },
    "Quote": {
      "type": "object",
      "required": ["quote", "job_id", "display_name", "segment_name"],
      "properties": {
        "quote": {"$ref": "#/$defs/Text"}, "job_id": {"$ref": "#/$defs/Text"},
        "display_name": {"$ref": "#/$defs/Text"}, "segment_name": {"$ref": "#/$defs/Text"}
      }
    },
    "ThemeResult": {
      "allOf": [
        {"$ref": "#/$defs/Theme"},
        {"type": "object", "required": ["direction", "mentions", "share", "evidence"], "properties": {
          "direction": {"enum": ["resonates", "concern"]}, "mentions": {"$ref": "#/$defs/Count"},
          "share": {"$ref": "#/$defs/Share"}, "evidence": {"type": "array", "items": {"$ref": "#/$defs/Quote"}}
        }}
      ]
    },
    "Group": {
      "type": "object",
      "required": ["stance", "claims", "consensus", "other_themes", "objections"],
      "properties": {
        "stance": {"$ref": "#/$defs/Distribution"},
        "claims": {"type": "array", "items": {"$ref": "#/$defs/ClaimDistribution"}},
        "consensus": {"type": "array", "items": {"$ref": "#/$defs/ThemeResult"}},
        "other_themes": {"type": "array", "items": {"$ref": "#/$defs/ThemeResult"}},
        "objections": {"type": "array", "items": {"$ref": "#/$defs/Quote"}}
      }
    },
    "Segment": {
      "type": "object",
      "required": ["segment_id", "segment_name"],
      "properties": {"segment_id": {"$ref": "#/$defs/Text"}, "segment_name": {"$ref": "#/$defs/Text"}}
    },
    "RoundtableSummary": {
      "allOf": [
        {"$ref": "#/$defs/Group"},
        {
          "type": "object",
          "required": ["schema_version", "mode", "plan_id", "preset", "panel_name", "panel_source", "request", "planned_calls", "completed_calls", "missing_job_ids", "fault_lines", "segments", "panelists", "follow_ups"],
          "properties": {
            "schema_version": {"const": "ask-the-panel-summary-v1"},
            "mode": {"enum": ["roundtable", "interview"]},
            "plan_id": {"type": "string", "pattern": "^[0-9a-f]{64}$"},
            "preset": {"enum": ["pulse", "quick", "standard", "large", "custom", null]},
            "panel_name": {"$ref": "#/$defs/Text"},
            "panel_source": {"enum": ["saved", "provisional"]},
            "request": {"$ref": "#/$defs/PromptRequest"},
            "planned_calls": {"$ref": "#/$defs/Count"},
            "completed_calls": {"$ref": "#/$defs/Count"},
            "missing_job_ids": {"type": "array", "items": {"$ref": "#/$defs/Text"}},
            "fault_lines": {"type": "array", "items": {
              "type": "object", "required": ["kind", "claim_id", "label", "variance", "segments"], "properties": {
                "kind": {"enum": ["stance", "claim"]}, "claim_id": {"type": ["string", "null"]}, "label": {"$ref": "#/$defs/Text"},
                "variance": {"type": "number", "exclusiveMinimum": 0},
                "segments": {"type": "array", "minItems": 2, "items": {"allOf": [{"$ref": "#/$defs/Segment"}, {"$ref": "#/$defs/Distribution"}]}}
              }
            }},
            "segments": {"type": "array", "items": {
              "allOf": [{"$ref": "#/$defs/Segment"}, {"$ref": "#/$defs/Group"}, {
                "required": ["planned_calls"], "properties": {"planned_calls": {"$ref": "#/$defs/Count"}}
              }]
            }},
            "panelists": {"type": "array", "items": {"allOf": [
              {"$ref": "#/$defs/PanelistResponse"}, {"$ref": "#/$defs/Segment"}, {"$ref": "#/$defs/Job"},
              {"required": ["display_name"], "properties": {"display_name": {"$ref": "#/$defs/Text"}}}
            ]}},
            "follow_ups": {"type": "array", "items": {"allOf": [
              {"$ref": "#/$defs/FollowUp"}, {"$ref": "#/$defs/Segment"},
              {"required": ["display_name"], "properties": {"display_name": {"$ref": "#/$defs/Text"}}}
            ]}}
          }
        }
      ]
    }
  }
}
```
