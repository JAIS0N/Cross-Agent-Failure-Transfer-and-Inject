# PFTI design, frozen for Step 5 (Prof. Hailu, Nov 13, step B4)

No change to the design or any threshold after this point. `pfti/tests/test_step4.py::test_stepB_frozen_parameters`
fails if any value below changes. Frozen at the commit tagged `pfti-frozen-v1`.

| Part | Frozen value | Where |
|---|---|---|
| Interception | Every tool call is checked before it runs and recorded after | `bench/core_matrix.py` |
| Match | What broke: folder (writes, listing), file, endpoint, table, disk (writes at least as large); names normalized (paths keep case; endpoints lower case, no trailing slash; tables lower case, no `public.`) | `core/cause.py` |
| Visible state | A warning is dropped if the folder's visible permission flag changed | `core_matrix._visible_state_changed` |
| Classifier | `InvalidArgument` = the agent's own input, not shared; vague errors shared but never ended by a success | `core/cause.classify` |
| Expiry | Starts at 16 steps (2 x 8 turns); same failure after expiry re-activates the warning and doubles its lifetime; cap 128 steps; a teammate's success at the broken thing ends it and resets the lifetime (real obstacles only) | `core_matrix._evidence_expiry` |
| Hold | Once per agent per cause; a repeat goes through; at most 2 warnings shown per hold | `core_matrix._run_agent` |
| Warning text | Teammate's error and reason + "What worked" (first same-tool success after it) | `core_matrix.render_warning` |
| Agent loop | 8 turns per agent, one tool call per turn, replies capped at 512 tokens | `core_matrix.run_scenario` |

How the expiry parameters were set: from the protocol (an agent has at most 8 turns, so a warning lasts two
agents' turn budgets) and standard exponential backoff, not from any task or result.
