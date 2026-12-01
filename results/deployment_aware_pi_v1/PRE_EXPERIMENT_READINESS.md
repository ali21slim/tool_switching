# Pre-experiment readiness

The pre-collection gate passed. The [machine-readable report](verification/readiness.json) records evidence and executable hashes. The [frozen collection configuration](configs/collection-frozen.json) records the numerical budget, resource limits and roster identities.

| Check | Observed evidence |
| --- | --- |
| Canonical build and regression suite | Five native tests passed. Python ran 67 tests and 67 subtests. Four tests were skipped for Linux-only support or unavailable historical campaigns. |
| Collector starts the published PI search from the verified C-B&B snapshot | Five published replays agreed on initial witness and bound, root bound, final witness, objective, proof, and nodes across both original routing decisions. |
| Teacher and features | Historical targeted replay agreed on r=10–13 and the original online teacher agreed on r=2–9. The pilot retained 137 complete vectors across r=2–13 and six censored vectors for audit. Strict validation rejected 14 malformed or incomplete label variants. |
| Search accounting | Eight instrumented final solves agreed with the canonical worker. The tests reconciled nested clocks and model accounting. A synthetic fixture with a known optimum exercised the PI root-proof path and produced zero labels. |
| Recovery and resource safeguards | Real two-worker discovery and teacher interruptions preserved committed records and left no orphan workers. Both resumed campaigns produced the same 50 recorded state identities with identical continued costs where available. Separate tests killed an active worker, checked reservation release, and showed that an expired parent deadline launches no child. |
| Historical models | Both historical exports matched Python scoring and decisions on 240 saved train/validation states each. The current scikit-learn emitted an older-version warning while loading the historical scaler. The checks used its saved statistics. |
| Pilot state supply | All 24 training originals completed the supply sweep. Eight were solved during preprocessing. The unresolved snapshots represented both historic routes, with 11 PE and five PI routes. State captures covered all requested buckets. |

The first label pilot reached its 420-second wall budget after preprocessing 14 of 24 selected originals. Its complete labels and censoring were retained. The separate supply sweep measured all 24 originals without running every candidate replay. The high-r runtime projection is uncertain, especially at r=13, where the label pilot observed one successful vector. The frozen hard ceilings are 28 worker-hours and 14 wall-hours for training and five worker-hours and 2.5 wall-hours for validation, using two contained workers in each campaign.

Model export verification for newly trained models, complete reconstructed-versus-native evaluation parity, repeat timings and seed robustness remain later phase gates. The published-versus-student distribution shift and the absence of incumbent and bound features remain limitations of the approved feature methodology.

