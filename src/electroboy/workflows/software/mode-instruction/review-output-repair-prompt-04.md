```

Return exactly one JSON object matching the review output
contract. Do not add or remove findings. Preserve severity,
status, artifact, location, rationale, requested_change, and
commit values when they are present. If an issue lacks a summary,
derive a short non-empty one-line summary from the issue fields or
from the raw final response. If no specific finding can be
recovered, return ok=false with an empty issues array and explain
that the output could not be repaired.
