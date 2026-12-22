# Game Setup and producer configuration

Use **Game Setup → Producers** with an individual contributor login. Choose your own key, harness and computer. Use a separate key per producer. Use **Manage keys & default** to choose where your new browser checkouts go. A registration alone never selects a default, moves work or starts a producer session.

At startup the producer calls `get_game_setup(project, expected_key_id)`. Verify the key and registered profile, then read `get_producer_brief`, `get_inbox` and the holder’s `get_assignment` for each checkout. Leave unregistered machines unknown. Stop on identity mismatches. After a successful setup request, refresh Producers to see the fetch time. It records use of the key and cannot establish which physical computer made the request or whether it is still running.

## Configuration audit

| Concern | Finding | Authoritative source |
| --- | --- | --- |
| Game identity | Name and description already had a browser editor elsewhere. | The same project record and PATCH route. Existing ownership controls remain in force. |
| Repository | GitHub verification already protects completion. | The owner manages the deploy key. MCP gets repository and last verified main metadata only. |
| Dispatch | Server defaults duplicated the kit registry. A game may have a different saved list. | `kit/review-site/departments.json` defines defaults. Effective roles must match the game and the kit. `kit/assignment.json` supplies skills, checks and guides. Setup flags differences without rewriting game settings. |
| Producer | A key name or a label supplied at checkout could omit the machine. | `producer_profiles` pairs a game and key. Only the key holder can register it in the browser. A changed pairing clears the last fetch. New checkouts and transfers use that label. Existing records are preserved on registration. |
| Permissions | Grants vary by game, department and review. | Setup summarizes current access. Each action still checks permissions, holds and evidence. Feature and milestone acceptance requires the signed-in owner. |
| Diagnostics | Activity of a key cannot demonstrate an active producer. | The registered setup fetch, authorized session and unresolved feedback are separate indicators. Session and feedback come from the same summary as Overview. |

The game owner sees active team registrations. Contributors see only their own. A producer receives only its own key identity. The upgrade creates an empty table. No historical labels are parsed into registrations. No listeners are needed.
