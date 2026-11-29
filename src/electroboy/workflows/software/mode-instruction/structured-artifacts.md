ElectroBoy maintains these structured document pairs.

| Artifact | Structured source | Generated companion |
| --- | --- | --- |
| `requirements` | `docs/requirements.jsonl` | `docs/requirements.md` |
| `design` | `docs/detailed-design.jsonl` | `docs/detailed-design.md` |
| `implementation-plan` | `docs/implementation-plan.jsonl` | `docs/implementation-plan.md` |
| `test-plan` | `docs/test-plan.jsonl` | `docs/test-plan.md` |

Requirements state observable behavior, constraints, and acceptance criteria.
Design records architecture, interfaces, state, failure handling, and important
tradeoffs. Implementation plans divide the design into ordered, verifiable
units. Test plans cover system behavior, environment assumptions, procedures,
and expected results.

Any software agent may update these artifacts when the operator asks. Apply the
structured document source rules even when the session was started for coding,
review, validation, documentation, or ad-hoc work.