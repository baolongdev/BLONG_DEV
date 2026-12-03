import asyncio
import json
import websockets

from xiaozhi.knowledge.heineken import search
from xiaozhi.knowledge.heineken.retriever import _market_matches, _speech_ready_text
from xiaozhi.mcp.dispatcher import Dispatcher
from xiaozhi.mcp.registry import registry
from xiaozhi import identity, storage
from xiaozhi.connection_manager import ConnectionManager


def test_heineken_retrieval_returns_sources_and_review_state():
    result = search("Heineken Silver nhẹ êm mà đậm chất")
    assert result["available"] is True
    assert result["results"][0]["source_url"].startswith("https://")
    assert result["results"][0]["requires_review"] is True


def test_imported_knowledge_records_are_retrievable():
    project = search("HCMUT Heineken robot G1 bốc xếp")
    assert project["results"][0]["id"] == "brand-g1-hcmut-004"
    assert "june 18, 2026" in project["results"][0]["text"].casefold()
    assert "Ho Chi Minh City University of Technology" in project["results"][0]["text"]
    assert "ĐHQG" not in project["results"][0]["text"]
    product = search("Heineken 0.0 Việt Nam nồng độ cồn")
    assert any(item["id"] == "product-zero-vn-006" for item in product["results"])
    assert not any("sft" in item["id"].lower() or "eval" in item["id"].lower()
                   for item in project["results"] + product["results"])


def test_retrieval_handles_brand_stt_variants_and_product_typos():
    for query in ("Hayneken sliver", "Haynicken silver", "high niken silver", "hai ni ken sil ver", "hai ni ken bac"):
        result = search(query, top_k=3)
        assert result["available"] is True, query
        assert result["recognized_entities"] == ["Heineken"]
        assert any(item["id"] == "brand-silver-vn-003" for item in result["results"])


def test_retrieval_understands_spoken_zero_zero_and_no_diacritics():
    result = search("hai ni ken khong cham khong nong do con", top_k=5)
    assert result["available"] is True
    assert any(item["id"] == "product-zero-vn-006" for item in result["results"])
    assert result["product_aliases"]["khong cham khong"] == "0 0"


def test_retrieval_understands_spoken_campaign_and_brand_origin_phrases():
    campaign = search("Heineken khong gi khong the", top_k=5)
    assert any(item["id"] == "campaign-nowyoucan-007" for item in campaign["results"])
    origin = search("Heineken den tu dau", top_k=5)
    assert any(item["id"] == "brand-history-002" for item in origin["results"])


def test_broad_project_terms_retrieve_hcmut_g1_source():
    result = search("Heineken robot truong Bach Khoa pallet boc xep", top_k=5)
    assert any("research collaboration" in item["text"] for item in result["results"])


def test_vietnam_search_includes_global_documents():
    assert _market_matches("GLOBAL", "VN") is True
    assert _market_matches("VN", "VN") is True
    assert _market_matches("US", "VN") is False


def test_dynamic_price_or_promotion_question_does_not_return_stale_guess():
    for query in (
        "Heineken gia bao nhieu hom nay",
        "Heniken khuyen mai dang dien ra",
        "Heineken mua o dau",
        "Heineken ban o dau",
    ):
        result = search(query)
        assert result["available"] is False
        assert result["reason"] == "no_current_commercial_data"
        assert result["results"] == []


def test_brewery_locations_use_the_published_company_network():
    result = search("Heineken co nha may o dau")
    assert result["available"] is True
    assert result["results"][0]["id"] == "brand-company-001"
    assert "five breweries" in result["results"][0]["text"]


def test_company_question_is_not_misclassified_as_a_price_question():
    result = search("ban biet gi ve cong ty Heineken")
    assert result["reason"] != "no_current_commercial_data"
    assert any(item["id"] == "brand-company-001" for item in result["results"])
    for query in ("Heineken gia tri thuong hieu", "Heineken gia dinh sang lap"):
        assert search(query)["reason"] != "no_current_commercial_data"


def test_brand_only_question_with_spoken_filler_uses_general_brand_sources():
    result = search("noi ve hiniken", top_k=3)
    assert result["recognized_entities"] == ["Heineken"]
    assert result["available"] is True
    assert all(item["id"] in {
        "knowledge_base:entities", "knowledge_base_source:a_thuc_the",
        "brand-company-001", "brand-history-002", "faq-distinguish-008",
    } for item in result["results"])


def test_unrelated_stt_noise_does_not_return_arbitrary_heineken_sources():
    result = search("weather forecast tomorrow")
    assert result["available"] is False
    assert result["reason"] == "no_verified_match"


def test_heineken_mcp_tool_is_read_only_and_bounded():
    assert "self.heineken.search_knowledge" in registry.tools
    description = registry.tools["self.heineken.search_knowledge"].description
    assert "Alex is the nickname" in description
    assert "follow_up_prompt" not in description
    result = asyncio.run(Dispatcher().handle(
        "profile", {"jsonrpc": "2.0", "id": 99, "method": "tools/call",
                    "params": {"name": "self.heineken.search_knowledge",
                               "arguments": {"query": "Heineken 0.0"}}},
        session_id="s", envelope_session_id="s", enabled=["self.heineken.search_knowledge"]))
    payload = json.loads(result["result"]["content"][0]["text"])
    assert payload["available"] is True
    assert "follow_up_prompt" not in payload
    assert len(payload["results"]) <= 3
    assert all("source_url" not in item and "id" not in item for item in payload["results"])


def test_heineken_mcp_speech_context_expands_city_and_university_names():
    payload = registry.tools["self.heineken.search_knowledge"].handler(
        {"query": "HCMUT Heineken G1 project TP.HCM"}
    )
    rendered = json.dumps(payload, ensure_ascii=False)

    assert "Ho Chi Minh City University of Technology, Vietnam National University Ho Chi Minh City" in rendered
    assert "Unitree G 1" in rendered
    for abbreviation in ("TP.HCM", "TPHCM", "HCMUT", "ĐHQG", "source_url", "brand-g1"):
        assert abbreviation.casefold() not in rendered.casefold()


def test_spoken_rag_facts_have_no_suggested_choices():
    result = search("HCMUT Heineken robot G1 bốc xếp")
    assert result["available"] is True
    assert "follow_up_options" not in result
    assert "follow_up_prompt" not in result
    assert "Do not offer numbered choices" in result["answer_guidance"]
    assert "http" not in result["results"][0]["text"]
    assert "HCMUT" not in result["results"][0]["text"]
    assert "G 1" in result["results"][0]["text"]
    assert result["results"][0]["source_url"].startswith("https://")


def test_user_asks_a_new_topic_without_numbered_choices():
    dispatcher = Dispatcher()

    async def call(profile, query, source="remote"):
        reply = await dispatcher.handle(
            profile, {"jsonrpc": "2.0", "id": query, "method": "tools/call",
                      "params": {"name": "self.heineken.search_knowledge",
                                 "arguments": {"query": query}}},
            session_id="s", envelope_session_id="s",
            enabled=["self.heineken.search_knowledge"], source=source)
        return json.loads(reply["result"]["content"][0]["text"])

    async def run():
        first = await call("profile-a", "Heineken có sản phẩm nào?")
        new_question = await call("profile-a", "Heineken không chấm không là gì?")
        bare_choice = await call("profile-a", "ý hai")
        return first, new_question, bare_choice

    first, new_question, bare_choice = asyncio.run(run())
    assert first["available"] is True
    assert "follow_up_prompt" not in first
    assert any("zero point zero" in item["text"] for item in new_question["results"])
    assert bare_choice["available"] is False
    assert bare_choice["reason"] == "query_too_short"


def test_robot_introduction_uses_alex_nickname_without_brand_confusion():
    for query in ("Alex là ai?", "Giới thiệu về bạn", "Bạn tên gì?"):
        result = search(query)
        assert result["available"] is True
        assert [item["id"] for item in result["results"]] == ["robot-identity-local"]
        assert "Alex is the nickname" in result["results"][0]["text"]
        assert "Unitree G 1" in result["results"][0]["text"]
        assert result["results"][0]["requires_review"] is False
    brand = search("Alex, hãy giới thiệu về Heineken")
    assert brand["available"] is True
    assert all(item["id"] != "robot-identity-local" for item in brand["results"])


def test_spoken_text_expands_names_without_leaking_metadata():
    spoken = _speech_ready_text(
        "Robot G1 ở TP.HCM dùng AI, PCM và MCP. market: VN\n"
        "status: pending_review\nĐHQG TP.HCM hợp tác với HCMUT."
    )
    assert "G 1" in spoken
    assert "ho chi minh city" in spoken.casefold()
    assert "artificial intelligence" in spoken
    assert "pulse-code modulation audio" in spoken
    assert "Model Context Protocol" in spoken
    assert "Vietnam National University Ho Chi Minh City" in spoken
    assert "market:" not in spoken and "status:" not in spoken
    assert "người đó là ai" in _speech_ready_text("người đó là ai")


def test_heineken_rag_is_discovered_and_called_through_xiaozhi_websocket(tmp_path, monkeypatch):
    monkeypatch.setenv("G1_XIAOZHI_DB", str(tmp_path / "heineken-mcp.sqlite3"))
    monkeypatch.setenv("G1_ENV", "development")
    monkeypatch.setattr(identity, "get_device_id", lambda: "3c:6d:66:1f:79:6a")
    manager = ConnectionManager()
    observed = {}
    completed = asyncio.Event()

    async def no_robot_input(*args, **kwargs):
        return None

    monkeypatch.setattr(manager, "_start_robot_input", no_robot_input)
    monkeypatch.setattr(manager, "_stop_robot_input", no_robot_input)

    async def server(ws):
        hello = json.loads(await asyncio.wait_for(ws.recv(), timeout=3))
        observed["mcp_advertised"] = hello["features"]["mcp"]
        await ws.send(json.dumps({"type": "hello", "transport": "websocket",
                                  "session_id": "heineken-mcp-session",
                                  "audio_params": {"format": "opus", "sample_rate": 24000,
                                                   "channels": 1, "frame_duration": 60}}))
        await ws.send(json.dumps({"session_id": "heineken-mcp-session", "type": "mcp",
                                  "payload": {"jsonrpc": "2.0", "id": 1,
                                              "method": "tools/list", "params": {}}}))
        listed = json.loads(await asyncio.wait_for(ws.recv(), timeout=3))
        observed["listed_tools"] = [item["name"] for item in listed["payload"]["result"]["tools"]]
        await ws.send(json.dumps({"session_id": "heineken-mcp-session", "type": "mcp",
                                  "payload": {"jsonrpc": "2.0", "id": 2,
                                              "method": "tools/call", "params": {
                                                  "name": "self.heineken.search_knowledge",
                                                  "arguments": {"query": "HCMUT Heineken robot G1"}}}}))
        called = json.loads(await asyncio.wait_for(ws.recv(), timeout=3))
        observed["tool_response"] = json.loads(called["payload"]["result"]["content"][0]["text"])
        completed.set()
        await asyncio.sleep(0.1)

    async def run():
        server_handle = await websockets.serve(server, "127.0.0.1", 8771)
        try:
            row = storage.save_profile({
                "name": "Heineken RAG integration test", "device_id": "02:11:22:33:44:55",
                "websocket_url": "ws://127.0.0.1:8771", "auto_reconnect": False,
                "mcp_enabled": True, "mcp_tools": ["self.heineken.search_knowledge"],
            })
            await manager.connect(row["id"])
            await asyncio.wait_for(completed.wait(), timeout=5)
        finally:
            await manager.shutdown()
            server_handle.close()
            await server_handle.wait_closed()

    asyncio.run(run())
    assert observed["mcp_advertised"] is True
    assert "self.heineken.search_knowledge" in observed["listed_tools"]
    result = observed["tool_response"]
    assert result["available"] is True
    assert any("research collaboration" in item["text"] for item in result["results"])


DEMO_QUESTIONS = (
    ("Hi, can you introduce yourself and tell me how you could help our brewery teams?",
     {"robot-identity-local", "brand-g1-hcmut-004"}),
    ("If you joined one of our breweries tomorrow, what task would you start with, and why?",
     {"faq-project-009"}),
    ("What can you tell me about HEINEKEN's Vung Tau brewery?", {"brand-vung-tau-013"}),
    ("How could you help our Vung Tau colleagues make their daily work safer and easier?",
     {"brand-robotics-pilot-014"}),
    ("If you could suggest one innovation for HEINEKEN Vung Tau, what would it be and why?",
     {"brand-robotics-pilot-014"}),
)


def test_five_priority_demo_questions_retrieve_english_evidence():
    for question, required in DEMO_QUESTIONS:
        result = search(question)
        assert result["available"], question
        assert required <= {item["id"] for item in result["results"]}, question
        assert "Respond in natural English" in result["answer_guidance"]
        assert all("tiếng Việt" not in item["text"] for item in result["results"])


def test_demo_paraphrases_retrieve_topics_not_fixed_answers():
    cases = (
        ("Who are you and how can you help brewery teams?", "robot-identity-local"),
        ("What first task would you try at a brewery?", "faq-project-009"),
        ("Tell us about the plant in Phu My", "brand-vung-tau-013"),
        ("How could robot handling make work safer?", "faq-project-009"),
        ("Suggest a carton packaging innovation", "brand-robotics-pilot-014"),
    )
    for question, expected in cases:
        result = search(question)
        assert expected in {item["id"] for item in result["results"]}, question


def test_vung_tau_aliases_keep_historical_facts_dated():
    for alias in ("Vung Tau", "Vũng Tàu", "Phu My", "My Xuan"):
        result = search(f"Tell me about {alias} brewery")
        record = result["results"][0]
        assert record["id"] == "brand-vung-tau-013"
        for fact in ("2017", "September 24, 2022", "40 hectares", "11 million hectoliters",
                     "not independently verified current", "2024", "15 percent"):
            assert fact in record["text"]
    general = search("Heineken global history")
    assert all(item["id"] != "brand-vung-tau-013" for item in general["results"])


def test_pilot_is_proposed_and_includes_real_evaluation_criteria():
    record = search("Suggest an innovation for Vung Tau")['results'][0]
    for phrase in ("proposed", "controlled workstation", "risk assessment", "operator feedback",
                   "grasp success rate", "cycle time", "handling accuracy", "not an existing certified"):
        assert phrase in record["text"]
    assert "percent" not in record["text"]


def test_all_runtime_documents_are_english_and_metadata_stays_private():
    from xiaozhi.knowledge.heineken.retriever import _DOCUMENTS
    assert all("language: vi" not in item["text"] for item in _DOCUMENTS)
    for question, _required in DEMO_QUESTIONS:
        result = registry.tools["self.heineken.search_knowledge"].handler({"query": question})
        assert set(result) == {"available", "reason", "answer_guidance", "results"}
        assert "English" in result["answer_guidance"]
        assert all(set(item) == {"title", "text", "requires_review"} for item in result["results"])
        assert "source_url" not in json.dumps(result)


def test_vietnamese_toast_remains_understandable_with_english_context():
    result = search("Một, hai, ba!")
    assert "DÔ! Cheers" in result["results"][0]["text"]
    assert "Never pressure" in result["results"][0]["text"]


def test_contextual_followup_query_has_relevant_evidence():
    # Conversation memory belongs to Xiaozhi. The tool receives the resolved
    # subject through its existing query argument; no new public fields.
    first = search("Tell me about Vung Tau brewery")
    followup = search("What about the Vung Tau heat pump in 2024?")
    assert first["results"][0]["id"] == followup["results"][0]["id"]
    assert "15 percent" in followup["results"][0]["text"]
