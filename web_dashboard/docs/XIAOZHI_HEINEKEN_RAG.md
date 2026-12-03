# HEINEKEN English knowledge for Xiaozhi

## Runtime architecture

The existing embedded MCP tool remains `self.heineken.search_knowledge`. Its public input and output schemas are unchanged. Xiaozhi discovers it inside its authenticated WebSocket session, calls it with a query, and receives bounded English titles, facts, review flags and answer guidance. This is local Markdown retrieval; no vector database, embeddings or additional infrastructure is used. The registry never initiates hardware actions.

`backend/xiaozhi/knowledge/heineken/retriever.py` loads the runtime knowledge base, local Alex identity and records in `imported/` at process import. The source catalog is not answerable. Partner forms in `docs/heineken-knowledge/` are not indexed. Source URLs and identifiers stay in local retrieval results for auditing, but are omitted from the public MCP speech payload. Brand approval remains pending; source verification is not brand approval.

## English behavior and factual limits

All indexed facts and titles are English. MCP tool discovery and returned answer guidance explicitly request natural English, normally two to four sentences and thirty to seventy words. English speech cleanup expands names and technical abbreviations; Vietnamese names, slogans and cheers remain when appropriate. No numbered follow-up prompts are added. Both explicit connection greeting paths now send “Hello”. These instructions guide the external model; they cannot guarantee its language when an external persona overrides them or the model skips the tool. Review the optional short persona in `docs/XIAOZHI_HEINEKEN_PERSONA_EN.md` on the Xiaozhi server. No existing account persona is overwritten.

Sources include the corporate About Us page, global brand history, the March 2019 Silver launch, the September 24, 2022 Vung Tau inauguration, the June 2025 sustainability report describing 2024 results, and the university's June 2026 collaboration announcement. Each runtime record links its sources. Vung Tau's approximately forty hectares and eleven million hectoliters annually are explicitly 2022 figures. The fifteen percent average monthly purchased thermal energy reduction relates to the 2024 heat pump. No current capacity, staffing, installation or improvement figures are inferred. Proposals and technical explanations are labeled as research guidance, not verified operational capabilities.

## Retrieval and context

English and Vietnamese queries retain brand spelling correction. Location aliases include Vung Tau, Vũng Tàu, Phu My and My Xuan. Dedicated concept ranking distinguishes the brewery, company network, industrial collaboration, supervised pilot and product information. Unsupported current prices and offers return an English fallback. General brewery location questions can now retrieve the published network instead of being blocked unconditionally.

The local retriever is stateless. Context belongs to the Xiaozhi conversation server: the tool description asks the model to include the subject of follow-up questions in `query`, such as “Vung Tau heat pump” instead of “what about that?”. Context across a server-created new session is not guaranteed. No cross-profile conversation cache was introduced.

## Activate and rebuild

1. Keep MCP enabled for the desired profile and select `self.heineken.search_knowledge`.
2. After editing knowledge files, use the normal backend restart procedure from the repository root: `make be-stop` followed by `make be-start`. The stop target also cleans up backend camera child processes; the restarted backend restores its managed services. `make restart` additionally restarts the frontend and rebuilds it. The index rebuilds automatically at import; no separate indexing command exists.
3. Reconnect Xiaozhi so its new tool description is advertised during discovery. Local wake still works according to the existing session settings.
4. Review and optionally apply the English Persona in the Xiaozhi management console. Do not change credentials or device identity.

## Verification

Run `PYTHONPATH=backend pytest -q backend/tests/test_heineken_rag.py`. The suite checks all five exact demonstration questions and paraphrases, dated brewery facts, English speech output, responsible hospitality, bounded results, unchanged read-only schema and mocked WebSocket tool discovery/calls. Synthetic retrieval tests do not verify the external model's final wording, live speech recognition or physical robot playback. Live demonstrations must verify those separately.
