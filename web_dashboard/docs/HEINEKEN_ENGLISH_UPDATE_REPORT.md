# HEINEKEN English knowledge update report

## Changes

Converted all runtime knowledge records and the local Alex identity to English. Added dedicated Vung Tau history, a proposed packaging assistance pilot and industrial robotics explanations. Preserved source attribution and pending brand approval. Updated English tool discovery, answer guidance, conservative query normalization and greeting text. No new dependencies, databases or public tool/schema changes.

English is requested in both tool discovery and every tool result, including missing-information fallbacks. This is model guidance rather than a deterministic language translator. The externally managed Xiaozhi persona is not stored here and was not overwritten. An optional short English persona is provided separately. It has fewer than 300 words; the service token counter remains authoritative for its 2,000-token limit.

## Five demonstration questions

All five exact demonstration questions retrieve the following evidence, rather than fixed answers:

| Question | Evidence returned | Result |
| --- | --- | --- |
| Introduction and brewery teams | Alex identity, collaboration and supervised handling | PASS |
| First brewery task | Controlled, low-risk carton/pallet pilot and safety validation | PASS |
| Vung Tau brewery | Location, 2017 acquisition, September 2022 inauguration, dated area/capacity and 2024 heat pump | PASS |
| Safer and easier work | Supervised handling, risk assessment and operator responsibility | PASS |
| One innovation | Proposed vision-guided end-of-line packaging/carton pilot with evaluation criteria | PASS |

Paraphrases and Vung Tau/Vũng Tàu/Phu My/My Xuan aliases are covered. English and Vietnamese questions retrieve English facts; Vietnamese toast expressions remain available. The search index is in memory and rebuilt on backend process import. Follow-up topic resolution remains the responsibility of the external Xiaozhi conversation model; no profile-shared transcript storage was introduced.

## Verification

Command: `PYTHONPATH=backend pytest -q backend/tests/test_heineken_rag.py backend/tests/test_xiaozhi.py backend/tests/test_xiaozhi_mcp.py backend/tests/test_xiaozhi_phase3.py --tb=short`

Outcome: **80 passed**, including **26 HEINEKEN tests** and **54 Xiaozhi/MCP/OTA regression tests**. Two existing WebSocket deprecation warnings remain. Python compilation and `git diff --check` passed. No frontend source was changed for this update, so a frontend rebuild is not required.

The running backend was restarted preserving its G1 environment. `/api/health` returned HTTP 200. A manual MCP test through the existing dashboard API returned English Vung Tau facts and dated figures from the rebuilt runtime index. This verifies local backend integration, not a live remote Xiaozhi conversation.

## Limits and activation

Live Xiaozhi model language, speech recognition and physical robot playback were not tested. Select the existing tool for the profile, reconnect Xiaozhi to advertise its updated description, and review the optional server persona for English-only demonstrations. Existing credentials and device identity were not modified. No motion, networking or hardware-control logic changed. The only edits in the connection/orchestration modules are replacing the two Vietnamese greeting literals and greeting-event text with “Hello”.

Future updates: from the repository root run `make be-stop` followed by `make be-start`. The stop target also cleans up managed backend camera child processes. The restarted backend rebuilds the index automatically; reconnect Xiaozhi for tool rediscovery. The operator/server persona must be applied separately in the Xiaozhi management console if desired.

## Exact files modified or created by this update

- `backend/xiaozhi/knowledge/heineken/retriever.py`
- `backend/xiaozhi/knowledge/heineken/knowledge_base.md`
- `backend/xiaozhi/knowledge/heineken/robot_identity.md`
- `backend/xiaozhi/knowledge/heineken/imported/knowledge_base_source.md`
- `backend/xiaozhi/knowledge/heineken/imported/brand/brand-company-001.md`
- `backend/xiaozhi/knowledge/heineken/imported/brand/brand-g1-hcmut-004.md`
- `backend/xiaozhi/knowledge/heineken/imported/brand/brand-history-002.md`
- `backend/xiaozhi/knowledge/heineken/imported/brand/brand-robotics-concepts-015.md`
- `backend/xiaozhi/knowledge/heineken/imported/brand/brand-robotics-pilot-014.md`
- `backend/xiaozhi/knowledge/heineken/imported/brand/brand-silver-vn-003.md`
- `backend/xiaozhi/knowledge/heineken/imported/brand/brand-sustain-005.md`
- `backend/xiaozhi/knowledge/heineken/imported/brand/brand-vn-culture-012.md`
- `backend/xiaozhi/knowledge/heineken/imported/brand/brand-vung-tau-013.md`
- `backend/xiaozhi/knowledge/heineken/imported/campaign/campaign-nowyoucan-007.md`
- `backend/xiaozhi/knowledge/heineken/imported/faq/faq-distinguish-008.md`
- `backend/xiaozhi/knowledge/heineken/imported/faq/faq-project-009.md`
- `backend/xiaozhi/knowledge/heineken/imported/legal/legal-marketing-011.md`
- `backend/xiaozhi/knowledge/heineken/imported/legal/legal-responsible-010.md`
- `backend/xiaozhi/knowledge/heineken/imported/product/product-zero-vn-006.md`
- `backend/xiaozhi/mcp/registry.py`
- `backend/xiaozhi/one_click.py`
- `backend/xiaozhi/connection_manager.py`
- `backend/tests/test_heineken_rag.py`
- `docs/XIAOZHI_HEINEKEN_RAG.md`
- `docs/XIAOZHI_HEINEKEN_PERSONA_EN.md`
- `docs/HEINEKEN_ENGLISH_UPDATE_REPORT.md`
