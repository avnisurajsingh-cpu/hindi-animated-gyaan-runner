# Targeted Hindi script editorial repair

The private production source now repairs only the scenes and fields rejected by the strict editorial gate.

- Scene-local narration defects are mapped to exact 1-based scene numbers.
- Word-count and complete-sentence failures request narration-only repairs.
- Setting-diversity and visual-composition failures request visual-only repairs.
- Aggregate word-count failures are rebalanced across the affected narration set.
- Valid scenes and untargeted fields are preserved even when a provider returns a legacy full-scene envelope.
- The final scene-count, per-scene word-count, total word-count, Hindi finite-verb, setting-diversity and composition checks remain mandatory.
- Malformed scene counts are rejected before indexing; they are never silently padded or truncated.

Current production mode remains one Short per supervised run. Telegram approval remains mandatory and YouTube upload remains disabled.
