"""Bounded, local retrieval over the Heineken knowledge files shipped with G1.

Queries are normalized for Vietnamese diacritics, common brand STT variants and
small transcription typos. Retrieval remains source-backed; query expansion
helps find a document but never creates a fact or answer.
"""

import math
import re
import unicodedata
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path


_ROOT = Path(__file__).parent
_RUNTIME_SOURCE = _ROOT / "knowledge_base.md"
_ROBOT_IDENTITY_SOURCE = _ROOT / "robot_identity.md"
_IMPORTED_SOURCE = _ROOT / "imported"
_STOP_WORDS = {
    "va", "la", "cua", "co", "gi", "nao", "the", "duoc", "khong", "toi",
    "ban", "cho", "hoi", "ve", "mot", "nhung", "cac", "is", "the",
    "a", "an", "and", "or", "what", "which", "how", "about", "tell", "me",
    "you", "your", "our", "can", "could", "would", "it", "be", "to", "of", "in", "for", "with",
    "if", "hi", "hello", "do", "does", "are", "their", "my", "one", "why", "this", "that",
    "em", "anh", "chi", "oi", "nhe", "a", "the", "nay", "dang", "noi",
    "bao", "nhieu", "hien", "tai", "hom", "nay", "nam", "giup", "toi", "biet",
    "cho", "minh", "voi", "duoc", "khong", "co", "la", "sao", "the",
}
_URL = re.compile(r"https?://[^\s)>\]}]+", re.IGNORECASE)

_SPOKEN_TERMS = (
    (r"\bHEINEKEN\b", "Heineken"),
    (r"\bBIVINA\b", "Bivina"),
    (r"\bHCMUT\b", "Ho Chi Minh City University of Technology, Vietnam National University Ho Chi Minh City"),
    (r"\b(?:TP\.?\s*HCM|HCMC|TPHCM|HCM)\b", "Ho Chi Minh City"),
    (r"\bĐHQG\b", "Vietnam National University"),
    (r"\bSATRA\b", "Saigon Trading Group"),
    (r"\bG1\b", "G 1"),
    (r"\bAI\b", "artificial intelligence"),
    (r"\bMCP\b", "Model Context Protocol"),
    (r"\bPCM\b", "pulse-code modulation audio"),
    (r"\bTTS\b", "text to speech"),
    (r"\bASR\b", "automatic speech recognition"),
    (r"\bLLM\b", "large language model"),
    (r"\bRAG\b", "retrieval augmented generation"),
    (r"\bABV\b", "alcohol by volume"),
    (r"\bHeineken\s*0[.,]0\b", "Heineken zero point zero"),
)


def _speech_ready_text(raw: str) -> str:
    """Keep cited facts, omit markdown/URLs, and expand abbreviations for English speech."""
    lines = []
    skip_section = False
    for line in raw.splitlines():
        stripped = line.strip()
        if stripped.startswith("##"):
            skip_section = stripped.lstrip("# ").casefold() in {"source", "notes"}
            continue
        if (skip_section or not stripped or stripped.startswith(("#", "source:", "- source:", "http", "Do not "))
                or stripped.casefold().startswith(("source url:", "nguồn:", "notes:"))):
            continue
        if re.match(r"(?i)^(?:market|status|language|prepared_at|brand_approved|source_verified|ai_answerable|id|type):", stripped):
            continue
        line = re.sub(
            r"\s+\b(?:market|status|language|prepared_at|brand_approved|source_verified|ai_answerable):.*$",
            "", stripped, flags=re.IGNORECASE,
        )
        line = _URL.sub("", line).replace("**", "").lstrip("- ").strip(" (); ")
        if line:
            lines.append(line)
    text = " ".join(lines)
    for pattern, replacement in _SPOKEN_TERMS:
        # Expand technical initials without changing ordinary lowercase words.
        flags = 0 if pattern in {r"\bAI\b", r"\bMCP\b", r"\bRAG\b", r"\bPCM\b", r"\bWAV\b", r"\bAPI\b", r"\bLED\b"} else re.IGNORECASE
        text = re.sub(pattern, replacement, text, flags=flags)
    text = re.sub(r"\b(\d+(?:[.,]\d+)?)\s*kHz\b", r"\1 kilohertz", text, flags=re.IGNORECASE)
    text = re.sub(r"\bmono\b", "single channel", text, flags=re.IGNORECASE)
    months = ("January", "February", "March", "April", "May", "June",
              "July", "August", "September", "October", "November", "December")
    text = re.sub(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b",
                  lambda match: (f"{months[int(match[2]) - 1]} {int(match[1])}, {match[3]}"
                                 if 1 <= int(match[2]) <= 12 else match[0]), text)
    text = re.sub(r"(\d+(?:[.,]\d+)?)\s*%", r"\1 percent", text)
    text = re.sub(r"(?<!\d)0[.,]0(?!\d)", "zero point zero", text)
    text = re.sub(r"/\s*(\d+)\s*ml\b", r" per \1 milliliters", text, flags=re.IGNORECASE)
    text = re.sub(r"\b(\d+(?:[.,]\d+)?)\s*ml\b", r"\1 milliliters", text, flags=re.IGNORECASE)
    text = re.sub(r"\bml\b", "milliliters", text, flags=re.IGNORECASE)
    text = text.replace("×", " and ")
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > 1800:
        boundary = text.rfind(". ", 0, 1800)
        text = text[:boundary + 1] if boundary > 500 else text[:1800].rsplit(" ", 1)[0]
    return text


_SPOKEN_TITLES = {}  # Runtime record titles are already English.


# Typical Vietnamese speech recognition spellings/phonetic segmentations.
# The compact variants also catch tokenized output such as "hai ni ken".
_BRAND_ALIASES = {
    "heiniken": "heineken", "heinikin": "heineken", "heinekin": "heineken",
    "heniken": "heineken", "heneiken": "heineken", "hayneken": "heineken",
    "hainiken": "heineken", "hayniken": "heineken", "haynicken": "heineken", "hainikhen": "heineken",
    "highniken": "heineken", "highneken": "heineken", "hieniken": "heineken",
    "hieneken": "heineken", "heineken": "heineken",
}

# Query concepts map common spoken descriptions to terms used by the supplied
# corpus. They are intentionally small and topic-based, not answer templates.
_CONCEPTS = (
    ("vung_tau", {"vung tau", "phu my", "my xuan"},
     {"vung", "tau", "brewery", "2022", "expansion", "capacity", "hectares", "heat", "pump"}),
    ("brewery_support", {"brewery teams", "help our", "help the", "help brewery", "joined", "first task", "start with", "safer", "easier", "daily work", "colleagues"},
     {"robot", "research", "carton", "handling", "pallet", "supervised", "pilot", "safety"}),
    ("brewery_network", {"nha may", "breweries", "brewery location", "factory location"},
     {"company", "breweries", "hanoi", "da", "nang", "tien", "giang"}),
    ("innovation_pilot", {"innovation", "propose", "suggest", "pilot", "end of line", "workstation"},
     {"vision", "guided", "carton", "packaging", "pilot", "safety", "grasp", "accuracy", "feedback"}),
    (
        "product",
        {"bia", "beer", "loai bia", "dung uong", "hang", "sanpham", "san pham", "product", "silver", "original", "zero", "0",
         "0.0", "nong", "con", "alcohol", "abv", "vi", "huong", "taste",
         "thanh phan", "thanhphan", "ingredient", "ingredients", "calo", "calorie", "lon", "chai", "mau", "baoquan"},
        {"product", "products", "silver", "original", "0", "alcohol", "taste",
         "ingredients", "nhe", "em", "dam", "chat", "nuoc", "dai", "mach",
         "hoa", "houblon", "thanh", "phan", "ra", "mat", "viet", "nam"},
    ),
    (
        "company_or_history",
        {"cong ty", "congty", "company", "doanh nghiep", "doanhnghiep", "tap doan", "tapdoan", "thuong hieu", "thuonghieu", "brand",
         "lich su", "lichsu", "history", "nguon goc", "nguongoc", "den tu dau", "bat dau",
         "thanh lap", "ra doi", "nam thanh lap", "bao nhieu tuoi", "bao nhieu nam",
         "satra", "amsterdam", "gerard", "1873", "1991"},
        {"company", "business", "joint", "venture", "satra", "amsterdam", "gerard",
         "history", "origin", "1873", "1991", "heineken", "vietnam", "brand"},
    ),
    (
        "project",
        {"robot", "hcmut", "bachkhoa", "daihoc", "truong", "pallet", "box", "thung", "lon",
         "gap", "boc xep", "bocxep", "xep do", "xepdo", "cong nghiep", "congnghiep", "industrial", "du an", "duan", "hop tac", "unitree", "g1", "handling", "unloading", "manipulation", "robotics", "automation", "pilot", "engineers"},
        {"hcmut", "bach", "khoa", "dai", "hoc", "pallet", "box", "thung", "hang",
         "nap", "lon", "boc", "xep", "robot", "unitree", "g1", "nghien", "cuu"},
    ),
    (
        "responsibility_and_sustainability",
        {"trach nhiem", "trachnhiem", "lai xe", "laixe", "xe", "tuoi", "18", "tre em", "treem", "suc khoe", "suckhoe", "an toan", "antoan",
         "moi truong", "moitruong", "benvung", "sustainability", "nuoc", "xa hoi",
         "xahoi", "epuong", "uongnhanh", "bottomup", "coc", "ruoubia"},
        {"responsible", "responsibility", "environment", "social", "sustainability",
         "water", "drive", "age", "under", "18", "safety", "health", "no", "bottom", "up"},
    ),
    (
        "campaign_or_message",
        {"campaign", "chien dich", "chiendich", "slogan", "thong diep", "thongdiep", "nowyoucan",
         "open", "world", "0 gi 0 the", "0gi0the", "khong gi khong the", "khonggikhongthe", "quang cao", "quangcao", "marketing"},
        {"campaign", "message", "slogan", "now", "you", "can", "open", "world",
         "0", "khong", "the", "historical", "current"},
    ),
    (
        "culture_and_toast",
        {"dzo", "zo", "vo", "yo", "toast", "cheers", "nang ly", "nangly", "mot hai ba",
         "tram phan tram", "tramphantram", "100", "bottom up", "bottomup", "van hoa", "vanhoa", "vietnamese"},
        {"vietnamese", "etiquette", "toast", "cheers", "dzo", "zo", "vo", "yo",
         "tram", "phan", "tram", "drink", "alcohol"},
    ),
)

_CONCEPT_DOCUMENT_BOOSTS = {
    "vung_tau": {"brand-vung-tau-013"},
    "brewery_network": {"brand-company-001"},
    "brewery_support": {"brand-g1-hcmut-004", "faq-project-009", "brand-robotics-pilot-014"},
    "innovation_pilot": {"brand-robotics-pilot-014", "faq-project-009"},
    "product": {"product-zero-vn-006", "brand-silver-vn-003", "knowledge_base:products",
                "knowledge_base_source:b_thong_tin_san_pham"},
    "company_or_history": {"brand-company-001", "brand-history-002", "faq-distinguish-008",
                            "knowledge_base_source:a_thuc_the"},
    "project": {"brand-g1-hcmut-004", "faq-project-009", "knowledge_base:project",
                "knowledge_base_source:f_robot_tinh_nang_ky_thuat"},
    "responsibility_and_sustainability": {"legal-marketing-011", "legal-responsible-010",
                                          "brand-sustain-005", "knowledge_base:responsibility"},
    "campaign_or_message": {"campaign-nowyoucan-007", "knowledge_base:messages",
                             "knowledge_base_source:c_cac_thong_iep_a_xac_minh_khong_ong_nhat_loai"},
    "culture_and_toast": {"brand-vn-culture-012", "knowledge_base:culture",
                          "knowledge_base_source:e_van_hoa_viet_nam"},
}

_DYNAMIC_COMMERCIAL_TERMS = {
    "gia", "price", "prices", "cost", "khuyenmai", "promotion", "promotions",
    "giamgia", "sale", "uudai", "discount", "mua o dau", "buy", "sell", "store",
    "ban o dau", "diem ban", "diemban", "cuahang", "stock", "tonkho", "giao hang", "giaohang",
}
_CURRENT_TERMS = {
    "hom nay", "today", "hien nay", "hien tai", "current", "now", "dang dien ra", "sap dien ra",
}


def _normalize(value: str) -> str:
    value = unicodedata.normalize("NFKD", str(value or ""))
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    value = value.replace("đ", "d").replace("Đ", "D")
    return " ".join(re.sub(r"[^a-z0-9%]+", " ", value.casefold()).split())


def _asks_robot_identity(normalized: str) -> bool:
    return any(re.search(pattern, normalized) for pattern in (
        r"\balex (?:la ai|la gi|ten gi|la ten gi)\b",
        r"\b(?:introduce yourself|who are you|your name|who is alex)\b",
        r"\b(?:ban|minh|robot) (?:la ai|ten gi|ten la gi)\b",
        r"\bten (?:cua )?(?:ban|robot|alex)\b",
        r"\bgioi thieu (?:ve )?(?:ban|ban than|minh|robot|alex)\b",
    ))


def _metadata_and_body(text: str):
    metadata = {}
    if text.startswith("---\n"):
        _, frontmatter, body = text.split("---", 2)
        for line in frontmatter.splitlines():
            if ":" not in line:
                continue
            key, value = line.split(":", 1)
            metadata[key.strip()] = value.strip().strip("\"'")
        return metadata, body.lstrip()
    return metadata, text


def _sources(text: str, metadata: dict):
    values = []
    source_url = metadata.get("source_url") or metadata.get("source")
    if source_url:
        values.extend(_URL.findall(source_url))
    for line in text.splitlines():
        if line.casefold().lstrip().startswith(("source:", "- source:", "source url:")):
            values.extend(_URL.findall(line))
    values.extend(_URL.findall(text))
    seen = set()
    result = []
    for value in values:
        value = value.rstrip(".,;")
        if value not in seen:
            seen.add(value)
            result.append(value)
    return result


def _make_document(title: str, body: str, metadata=None, document_id=None):
    metadata = metadata or {}
    body = body.strip()
    if not body:
        return None
    sources = _sources(body, metadata)
    status = metadata.get("status", "pending_review")
    approved = str(metadata.get("brand_approved", "false")).casefold() == "true"
    answerable = str(metadata.get("ai_answerable", "true")).casefold() == "true"
    return {
        "id": document_id or _normalize(title).replace(" ", "_")[:100],
        "title": title.strip().strip("# "),
        "text": body[:5000],
        "source_url": sources[0] if sources else "",
        "sources": sources[:8],
        "market": metadata.get("market", "VN").upper(),
        "status": status,
        "ai_answerable": answerable,
        "requires_review": status != "local_configuration" and (status != "approved" or not approved),
    }


def _markdown_documents(path: Path):
    text = path.read_text(encoding="utf-8")
    metadata, body = _metadata_and_body(text)
    headings = list(re.finditer(r"(?m)^##\s+(.+?)\s*$", body))
    if headings and (path.name == "knowledge_base_source.md" or not metadata):
        docs = []
        for index, heading in enumerate(headings):
            start = heading.end()
            end = headings[index + 1].start() if index + 1 < len(headings) else len(body)
            title = heading.group(1).strip()
            doc = _make_document(title, body[start:end], metadata,
                                 f"{path.stem}:{_normalize(title).replace(' ', '_')[:70]}")
            if doc:
                docs.append(doc)
        return docs

    title = metadata.get("title")
    if not title:
        title_match = re.search(r"(?m)^#\s+(.+?)\s*$", body)
        title = title_match.group(1) if title_match else path.stem.replace("-", " ")
    body = re.sub(r"(?m)^#\s+.+?$", "", body, count=1).strip()
    doc = _make_document(title, body, metadata, metadata.get("id") or path.stem)
    return [doc] if doc else []


def _documents():
    documents = []
    paths = [_RUNTIME_SOURCE, _ROBOT_IDENTITY_SOURCE]
    if _IMPORTED_SOURCE.exists():
        paths.extend(sorted(_IMPORTED_SOURCE.rglob("*.md")))
    seen = set()
    for path in paths:
        if not path.is_file() or path.name.lower() == "readme.md":
            continue
        try:
            loaded = _markdown_documents(path)
        except (OSError, UnicodeError):
            continue
        for document in loaded:
            if document["id"] not in seen:
                seen.add(document["id"])
                documents.append(document)
    return documents


_DOCUMENTS = _documents()
_DOCUMENT_FREQUENCY = Counter(
    term for document in _DOCUMENTS
    for term in set(_normalize(f'{document["title"]} {document["text"]}').split())
)
_VOCABULARY = tuple(_DOCUMENT_FREQUENCY)
_DOC_TERMS = {
    document["id"]: {
        "title": set(_normalize(document["title"]).split()),
        "body": set(_normalize(document["text"]).split()),
    }
    for document in _DOCUMENTS
}


def _brand_normalize(query: str):
    tokens = _normalize(query).split()
    corrected = []
    recognized = False
    aliases = {}
    index = 0
    while index < len(tokens):
        # Join up to three adjacent words to handle phonetic STT segmentation.
        matched = False
        for width in (3, 2, 1):
            phrase = "".join(tokens[index:index + width])
            if width <= len(tokens) - index and phrase in _BRAND_ALIASES:
                corrected.append(_BRAND_ALIASES[phrase])
                recognized = True
                if phrase != "heineken":
                    aliases[" ".join(tokens[index:index + width])] = "heineken"
                index += width
                matched = True
                break
        if matched:
            continue
        token = tokens[index]
        if len(token) >= 7 and SequenceMatcher(None, token, "heineken").ratio() >= 0.77:
            aliases[token] = "heineken"
            token = "heineken"
            recognized = True
        corrected.append(token)
        index += 1
    return corrected, recognized, aliases


def _product_aliases(tokens):
    corrected = []
    aliases = {}
    index = 0
    while index < len(tokens):
        matched = False
        for width, variants, canonical in (
            (1, {"bac"}, "silver"),
            (2, {"sil ver", "sai ver", "sai vo"}, "silver"),
            (3, {"0 cham 0", "khong cham khong", "zero cham zero"}, "0 0"),
            (2, {"zero zero"}, "0 0"),
        ):
            phrase = " ".join(tokens[index:index + width])
            if width <= len(tokens) - index and phrase in variants:
                corrected.extend(canonical.split())
                aliases[phrase] = canonical
                index += width
                matched = True
                break
        if not matched:
            corrected.append(tokens[index])
            index += 1
    return corrected, aliases


def _correct_terms(tokens):
    # Preserve intent words even when they occur only in query vocabulary.
    # Otherwise English "safer" was corrected to the corpus word "after".
    intent_terms = {term for _name, triggers, _terms in _CONCEPTS
                    for trigger in triggers for term in _normalize(trigger).split()}
    corrected = []
    changes = {}
    for token in tokens:
        if token in _DOCUMENT_FREQUENCY or token in _STOP_WORDS or token in intent_terms or len(token) < 5 or token.isdigit():
            corrected.append(token)
            continue
        best, best_ratio = token, 0.0
        for candidate in _VOCABULARY:
            if abs(len(candidate) - len(token)) > 1 or len(candidate) < 5:
                continue
            ratio = SequenceMatcher(None, token, candidate).ratio()
            if ratio > best_ratio:
                best, best_ratio = candidate, ratio
        # Conservative fuzzy matching: at least 80% similar and bounded to
        # the short word errors typical of speech recognition.
        if best != token and best_ratio >= 0.80:
            corrected.append(best)
            changes[token] = best
        else:
            corrected.append(token)
    return corrected, changes


def _concept_expansion(tokens):
    query_set = set(tokens)
    query_text = " ".join(tokens)
    expansions = set()
    concepts = []
    for name, triggers, terms in _CONCEPTS:
        matched = False
        for trigger in triggers:
            trigger_tokens = _normalize(trigger).split()
            if len(trigger_tokens) == 1 and trigger_tokens[0] in query_set:
                matched = True
                break
            if len(trigger_tokens) > 1 and " ".join(trigger_tokens) in query_text:
                matched = True
                break
        if matched:
            concepts.append(name)
            expansions.update(terms)
    return expansions, concepts


def _dynamic_commercial_question(tokens):
    normalized_terms = set(tokens)
    query_text = " ".join(tokens)
    has_commercial = False
    for term in _DYNAMIC_COMMERCIAL_TERMS:
        parts = _normalize(term).split()
        if len(parts) > 1 and " ".join(parts) in query_text:
            has_commercial = True
            break
        if len(parts) == 1 and parts[0] in normalized_terms:
            # "gia" may mean price, family (gia đình), or value (giá trị).
            if parts[0] == "gia" and re.search(r"\bgia\s+(dinh|tri|toc)\b", query_text):
                continue
            has_commercial = True
            break
    has_current = any(
        (len(parts := _normalize(term).split()) == 1 and parts[0] in normalized_terms)
        or (len(parts) > 1 and " ".join(parts) in query_text)
        for term in _CURRENT_TERMS
    )
    current_campaign = has_current and any(
        " ".join(_normalize(term).split()) in query_text
        for term in ("campaign", "su kien", "event", "khuyen mai", "khuyenmai", "promotion")
    )
    seasonal_context = any(term in normalized_terms for term in {"xuan", "he", "thu", "dong"})
    purchase_context = (
        "mua" in normalized_terms
        and not seasonal_context
        and (
            "heineken" in normalized_terms
            or bool(normalized_terms & {"silver", "original", "0", "bia", "product"})
            or "o dau" in query_text
        )
    )
    return has_commercial or current_campaign or purchase_context


def _market_matches(document_market: str, requested_market: str | None) -> bool:
    if not requested_market:
        return True
    requested = str(requested_market).upper()
    allowed = {requested}
    if requested == "VN":
        allowed.add("GLOBAL")
    return str(document_market or "VN").upper() in allowed


def _unsupported_location_question(tokens):
    query_text = " ".join(tokens)
    asks_where = any(
        phrase in query_text
        for phrase in ("o dau", "where", "dia chi", "address", "location")
    )
    asks_factory_location = any(
        phrase in query_text
        for phrase in ("nha may", "factory", "factories", "brewery", "breweries", "san xuat")
    )
    return asks_where and asks_factory_location


def search(query: str, top_k: int = 3, market: str = "VN") -> dict:
    """Return bounded source-backed snippets, tolerant of likely STT errors."""
    normalized = _normalize(query)
    # Bare numbered replies belonged to the retired three-choice prompt.
    # They have no independent subject and must not retrieve arbitrary facts.
    if re.fullmatch(r"(?:(?:y|so|chon|muc) )?(?:1|2|3|mot|hai|ba)", normalized):
        return {"available": False, "reason": "query_too_short", "results": []}
    identity_intent = _asks_robot_identity(normalized)
    raw_tokens, brand_recognized, brand_aliases = _brand_normalize(query)
    raw_tokens, product_aliases = _product_aliases(raw_tokens)
    corrected_tokens, typo_corrections = _correct_terms(raw_tokens)
    if not corrected_tokens or not any(token not in _STOP_WORDS for token in corrected_tokens):
        return {"available": False, "reason": "query_too_short", "results": []}

    expansions, concepts = _concept_expansion(corrected_tokens)
    if identity_intent:
        concepts.append("robot_identity")
    terms = [term for term in corrected_tokens if term not in _STOP_WORDS]
    expanded_terms = expansions - set(terms) - _STOP_WORDS
    is_brand_only = not concepts and all(term == "heineken" or term in _STOP_WORDS for term in terms)

    if _dynamic_commercial_question(corrected_tokens):
        return {
            "available": False, "source": "heineken_runtime_knowledge", "market": market,
            "query": query, "recognized_brand": brand_recognized,
            "recognized_entities": ["Heineken"] if brand_recognized else [],
            "brand_aliases": brand_aliases,
            "product_aliases": product_aliases,
            "corrected_terms": typo_corrections, "matched_concepts": concepts,
            "results": [], "reason": "no_current_commercial_data",
            "answer_guidance": "Reply in English: I do not have verified current prices, offers or availability. Do not guess.",
        }
    if _unsupported_location_question(corrected_tokens) and not ("vung_tau" in concepts or "heineken" in corrected_tokens):
        return {
            "available": False, "source": "heineken_runtime_knowledge", "market": market,
            "query": query, "recognized_brand": brand_recognized,
            "recognized_entities": ["Heineken"] if brand_recognized else [],
            "brand_aliases": brand_aliases, "product_aliases": product_aliases,
            "corrected_terms": typo_corrections, "matched_concepts": concepts,
            "results": [], "reason": "no_verified_location_data",
            "answer_guidance": "Reply in English: I do not have a verified location for that brewery. Do not guess.",
        }

    scored = []
    for document in _DOCUMENTS:
        if document["id"] == "robot-identity-local" and not identity_intent:
            continue
        if identity_intent and "brewery_support" not in concepts and document["id"] != "robot-identity-local":
            continue
        if "vung_tau" not in concepts and document["id"] == "brand-vung-tau-013":
            continue
        if not _market_matches(document["market"], market):
            continue
        if not document.get("ai_answerable", True):
            continue
        doc_terms = _DOC_TERMS[document["id"]]
        title_terms, body_terms = doc_terms["title"], doc_terms["body"]
        score = 20.0 if identity_intent and document["id"] == "robot-identity-local" else 0.0
        matched_primary = set()
        for term in set(terms):
            if term in title_terms:
                weight = 3.0
                matched_primary.add(term)
            elif term in body_terms:
                weight = 1.0
                matched_primary.add(term)
            else:
                continue
            if term == "heineken":
                weight *= 0.25
            score += weight * math.log1p((len(_DOCUMENTS) + 1) / (1 + _DOCUMENT_FREQUENCY[term]))
        for term in expanded_terms:
            if term in title_terms:
                score += 0.55 * math.log1p((len(_DOCUMENTS) + 1) / (1 + _DOCUMENT_FREQUENCY[term]))
            elif term in body_terms:
                score += 0.22 * math.log1p((len(_DOCUMENTS) + 1) / (1 + _DOCUMENT_FREQUENCY[term]))
        if any(document["id"] in _CONCEPT_DOCUMENT_BOOSTS.get(concept, set()) for concept in concepts):
            score += 1.5
        if "brewery_network" in concepts and document["id"] == "brand-company-001":
            score += 15.0
        if "vung_tau" in concepts and document["id"] == "brand-vung-tau-013":
            score += 15.0
        if "innovation_pilot" in concepts and document["id"] == "brand-robotics-pilot-014":
            score += 25.0
        if "brewery_support" in concepts and document["id"] == "faq-project-009":
            score += 12.0
        if normalized and normalized in _normalize(f'{document["title"]} {document["text"]}'):
            score += 2.0
        # A brand-only question is intentionally answered from general brand
        # identity/history sources instead of every document mentioning it.
        if is_brand_only and document["id"] not in {
            "knowledge_base:entities", "knowledge_base_source:a_thuc_the",
            "brand-company-001", "brand-history-002", "faq-distinguish-008",
        }:
            continue
        # A brand token by itself must not make unrelated snippets appear
        # relevant to a detailed question.
        topic_terms = {term for term in terms if term not in {"heineken", "0"}}
        if (topic_terms and not identity_intent and not (matched_primary & topic_terms)
                and not (expanded_terms & (title_terms | body_terms))):
            continue
        if (not brand_recognized and not concepts and not identity_intent
                and len(matched_primary & topic_terms) < 2):
            continue
        if score:
            scored.append((score, document))

    scored.sort(key=lambda item: (-item[0], item[1]["id"]))
    results = []
    for score, document in scored[:max(1, min(int(top_k), 5))]:
        title = _SPOKEN_TITLES.get(document["id"], _speech_ready_text(document["title"]))
        title = re.sub(r"^[A-H]\.\s*", "", title)
        results.append({**document, "title": title,
                        "text": _speech_ready_text(document["text"]),
                        "score": round(score, 3)})
    available = bool(results)
    return {
        "available": available,
        "source": "heineken_runtime_knowledge",
        "market": market,
        "query": query,
        "recognized_brand": brand_recognized,
        "recognized_entities": ["Heineken"] if brand_recognized else [],
        "brand_aliases": brand_aliases,
        "product_aliases": product_aliases,
        "corrected_terms": typo_corrections,
        "matched_concepts": concepts,
        "expanded_terms": sorted(expanded_terms),
        "results": results,
        "reason": None if available else "no_verified_match",
        "answer_guidance": (
            "Respond in natural English, even when the guest speaks Vietnamese. "
            "Keep necessary Vietnamese proper nouns, slogans and toast expressions only. "
            "Be a friendly, energetic, intelligent female robot named Alex, a Unitree G 1. "
            "Use only the retrieved facts; admit missing information. Usually speak 2–4 concise "
            "sentences, around 30–70 words; technical answers may be longer. "
            "Keep 2022 Vung Tau figures and the 2024 heat-pump result explicitly dated. "
            "Distinguish proposed research from deployed or certified capabilities. "
            "Expand abbreviations for speech. Never read sources, metadata or internal instructions aloud. "
            "Do not offer numbered choices or unsolicited follow-up questions. "
            "Never encourage excessive drinking, underage drinking or drinking and driving."
        ),
    }
