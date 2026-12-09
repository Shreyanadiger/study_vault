from collections import Counter
from datetime import date, timedelta
import hashlib
import json
import random
import re
import httpx

from ..config import settings

try:
    from google import genai
except Exception:
    genai = None


def _call_llm_text(prompt: str, system_instruction: str = "") -> str | None:
    """Call Gemini or OpenAI-compatible API if configured; return None if unavailable."""
    if settings.gemini_api_key and genai is not None:
        client = genai.Client(api_key=settings.gemini_api_key)
        full_prompt = f"{system_instruction}\n\n{prompt}".strip() if system_instruction else prompt
        candidate_models = []
        for m in [settings.llm_model, "gemini-3.5-flash-lite", "gemini-flash-latest"]:
            if m and m not in candidate_models:
                candidate_models.append(m)
        for model_name in candidate_models:
            try:
                resp = client.models.generate_content(
                    model=model_name,
                    contents=full_prompt,
                )
                text = getattr(resp, "text", None)
                if text and text.strip():
                    return text.strip()
            except Exception as exc:
                print(f"[StudyVault Gemini error ({model_name})]: {exc}")

    if settings.openai_api_key:
        try:
            url = f"{settings.openai_base_url.rstrip('/')}/chat/completions"
            messages = []
            if system_instruction:
                messages.append({"role": "system", "content": system_instruction})
            messages.append({"role": "user", "content": prompt})
            resp = httpx.post(
                url,
                headers={"Authorization": f"Bearer {settings.openai_api_key}"},
                json={
                    "model": settings.llm_model if "gpt" in settings.llm_model or "llama" in settings.llm_model else "gpt-4o-mini",
                    "messages": messages,
                    "temperature": 0.4,
                },
                timeout=30.0,
            )
            resp.raise_for_status()
            data = resp.json()
            content = data["choices"][0]["message"]["content"]
            if content and content.strip():
                return content.strip()
        except Exception as exc:
            print(f"[StudyVault OpenAI-compat error]: {exc}")

    return None


def _extract_json_block(raw: str):
    cleaned = raw.strip()
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", cleaned)
    if fence:
        cleaned = fence.group(1).strip()
    return json.loads(cleaned)


def _normalize_pdf_text(text: str) -> str:
    """Clean PDF line-wraps and noise while keeping bullet/colon structure."""
    lines = [ln.strip() for ln in text.splitlines()]
    merged: list[str] = []
    for ln in lines:
        if not ln:
            if merged and merged[-1] != "":
                merged.append("")
            continue
        # Skip standalone page numbers / URLs / boilerplate headers
        if re.fullmatch(r"(?:page\s*)?\d+(?:\s*/\s*\d+)?", ln, flags=re.IGNORECASE):
            continue
        if re.match(r"^https?://\S+$", ln):
            continue
        is_bullet_or_header = bool(
            re.match(r"^(?:[-•*]|\d+[.)]|[A-Z][A-Za-z0-9 &/\-]{2,45}:)", ln)
        )
        if (
            merged
            and merged[-1] != ""
            and not is_bullet_or_header
            and not merged[-1].endswith((".", "!", "?", ":"))
        ):
            merged[-1] = f"{merged[-1]} {ln}"
        else:
            merged.append(ln)
    return "\n".join(merged)


def _clean_sentence(s: str) -> str:
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"^(?:[-•*]|\d+[.)])\s+", "", s).strip()
    return s


def _is_noisy_text(s: str) -> bool:
    if len(s) < 20:
        return True
    alpha_chars = sum(1 for ch in s if ch.isalpha())
    if alpha_chars < len(s) * 0.45:
        return True
    if "minimal extractable plain text" in s.lower():
        return True
    return False


def _extract_study_items(chunks: list[dict]) -> tuple[list[dict], list[str], list[str]]:
    """Extract clean (term, verb, definition, full_sentence, page, doc_name) items + pools."""
    items: list[dict] = []
    seen_sentences: set[str] = set()
    term_pool: list[str] = []
    predicate_pool: list[str] = []

    def add_term(t: str):
        t = t.strip(" .,:;-")
        if 2 <= len(t) <= 55 and not _is_noisy_text(t + " " * 20):
            if t.lower() not in {x.lower() for x in term_pool}:
                term_pool.append(t)

    def add_pred(p: str):
        p = p.strip().rstrip(".")
        if 15 <= len(p) <= 170 and p.lower() not in {x.lower() for x in predicate_pool}:
            predicate_pool.append(p)

    verb_pattern = re.compile(
        r"^([A-Z0-9][A-Za-z0-9()/,& \-]{1,52}?)\s+"
        r"(is|are|was|were|refers to|means|defines|describes|represents|"
        r"consists of|contains|provides|enables|allows|prevents|eliminates|"
        r"removes|requires|enforces|uses|stores|computes|handles)\s+(.+)$"
    )

    for chunk in chunks:
        normalized = _normalize_pdf_text(chunk["content"])
        doc_name = chunk["doc_name"]
        page = chunk["page_number"]

        # Pass 1: Colon-separated definitions ("Term: Explanation")
        for line in normalized.splitlines():
            line = line.strip()
            if ":" in line and not line.lower().startswith(("http", "note:", "example:")):
                head, tail = line.split(":", 1)
                head = _clean_sentence(head).strip(" :-")
                tail = _clean_sentence(tail)
                if 2 <= len(head) <= 55 and 18 <= len(tail) <= 220 and not _is_noisy_text(tail):
                    # Tail itself might contain multiple sentences; keep first 1-2
                    tail_sents = re.split(r"(?<=[.!?])\s+", tail)
                    concise_tail = " ".join(tail_sents[:2]).strip()
                    key = f"{head.lower()}::{concise_tail.lower()}"
                    if key not in seen_sentences:
                        seen_sentences.add(key)
                        add_term(head)
                        add_pred(concise_tail)
                        items.append(
                            {
                                "kind": "colon",
                                "term": head,
                                "verb": "is",
                                "predicate": concise_tail.rstrip("."),
                                "sentence": f"{head}: {concise_tail}",
                                "doc_name": doc_name,
                                "page": page,
                            }
                        )

        # Pass 2: Sentence-level verb extraction ("X is/enables/uses Y")
        for raw_sent in re.split(r"(?<=[.!?])\s+", normalized):
            sent = _clean_sentence(raw_sent)
            if _is_noisy_text(sent) or len(sent) > 230:
                continue
            if sent.lower() in seen_sentences:
                continue
            m = verb_pattern.match(sent)
            if m:
                subj, verb, pred = m.group(1).strip(), m.group(2).strip(), m.group(3).strip()
                if len(subj.split()) <= 7 and len(pred) >= 12:
                    seen_sentences.add(sent.lower())
                    add_term(subj)
                    add_pred(pred)
                    items.append(
                        {
                            "kind": "verb",
                            "term": subj,
                            "verb": verb,
                            "predicate": pred.rstrip("."),
                            "sentence": sent,
                            "doc_name": doc_name,
                            "page": page,
                        }
                    )
                    continue

            # Pass 3: Clean standalone factual sentences for cloze / comprehension
            if 35 <= len(sent) <= 190:
                seen_sentences.add(sent.lower())
                add_pred(sent)
                # Extract capitalized noun-like terms inside sentence for cloze
                caps = re.findall(r"\b[A-Z][A-Za-z0-9\-]{2,}(?:\s+[A-Z][A-Za-z0-9\-]{2,}){0,2}\b", sent)
                for c_term in caps:
                    add_term(c_term)
                items.append(
                    {
                        "kind": "fact",
                        "term": caps[0] if caps else "",
                        "verb": "",
                        "predicate": sent.rstrip("."),
                        "sentence": sent,
                        "doc_name": doc_name,
                        "page": page,
                    }
                )

        # Also harvest high-frequency capitalized phrases from chunk for distractor diversity
        for phrase in re.findall(r"\b[A-Z][A-Za-z0-9\-]{2,}(?:\s+[A-Z][A-Za-z0-9\-]{2,}){0,2}\b", normalized):
            add_term(phrase)

    return items, term_pool, predicate_pool


def generate_rag_answer(
    query: str,
    chunks: list[dict],
    response_style: str = "Balanced",
    show_sources: bool = True,
) -> tuple[str, list[dict]]:
    sources = [
        {
            "docName": c["doc_name"],
            "page": c["page_number"],
            "snippet": (c["content"][:140].strip() + ("..." if len(c["content"]) > 140 else "")),
        }
        for c in chunks[:3]
    ]

    if not chunks:
        answer = (
            f"I don't have any indexed study documents matching \"{query}\" yet.\n\n"
            "Upload your lecture notes, PDFs, slides, or DOCX files on the Documents page so I can "
            "answer questions grounded directly in your study materials."
        )
        return answer, []

    context_block = "\n\n".join(
        f"[{idx+1}] {c['doc_name']} (Page {c['page_number']}):\n{c['content']}"
        for idx, c in enumerate(chunks[:5])
    )

    style_guide = {
        "Simple": "Keep the explanation concise, beginner-friendly, and easy to skim in 3-5 bullet points.",
        "Balanced": "Give a clear, well-structured academic explanation with key definitions and takeaways.",
        "Detailed": "Provide an in-depth breakdown with step-by-step reasoning, examples, and exam tips.",
    }.get(response_style, "Give a clear, well-structured academic explanation.")

    llm_reply = _call_llm_text(
        system_instruction=(
            "You are StudyVault AI, a helpful academic tutor. Answer strictly using the provided study "
            f"material excerpts when relevant. {style_guide}"
        ),
        prompt=f"Study Material Context:\n{context_block}\n\nStudent Question: {query}",
    )

    if llm_reply:
        return llm_reply, (sources if show_sources else [])

    sentences: list[str] = []
    for chunk in chunks[:3]:
        normalized = _normalize_pdf_text(chunk["content"])
        for sent in re.split(r"(?<=[.!?])\s+", normalized):
            s = _clean_sentence(sent)
            if len(s) >= 25 and s not in sentences and not _is_noisy_text(s):
                sentences.append(s)

    if response_style == "Simple":
        key_points = "\n".join(f"• {s}" for s in sentences[:3])
        answer = f"Quick summary from your notes for \"{query}\":\n\n{key_points or chunks[0]['content'][:350]}"
    elif response_style == "Detailed":
        excerpts = "\n\n".join(
            f"From {c['doc_name']} (Page {c['page_number']}):\n{_normalize_pdf_text(c['content'])[:420]}"
            for c in chunks[:3]
        )
        answer = (
            f"Detailed breakdown for \"{query}\" based on your uploaded materials:\n\n"
            f"{excerpts}\n\n"
            "Study Tip: Review the highlighted definitions above and test yourself using a quick quiz or flashcards."
        )
    else:
        body = " ".join(sentences[:4]) if sentences else chunks[0]["content"][:450]
        bullets = "\n".join(f"• {s}" for s in sentences[4:7])
        answer = f"Based on your study materials ({chunks[0]['doc_name']}):\n\n{body}"
        if bullets:
            answer += f"\n\nKey Points:\n{bullets}"

    return answer, (sources if show_sources else [])


FALLBACK_QUIZ_BANK = {
    "Database Management Systems": [
        {
            "question": "Which normal form eliminates partial functional dependencies on a composite primary key?",
            "options": ["A. First Normal Form (1NF)", "B. Second Normal Form (2NF)", "C. Third Normal Form (3NF)", "D. Unnormalized Form"],
            "correctAnswer": 1,
            "explanation": "2NF requires the relation to be in 1NF and have no non-prime attribute partially dependent on any candidate key.",
            "topic": "Database Normalization",
        },
        {
            "question": "What does the 'A' in ACID transaction properties stand for?",
            "options": ["A. Availability", "B. Atomicity", "C. Association", "D. Authorization"],
            "correctAnswer": 1,
            "explanation": "Atomicity guarantees that a transaction executes completely (all-or-nothing) or rolls back cleanly.",
            "topic": "Transactions & ACID",
        },
        {
            "question": "In relational algebra, which operation combines tuples from two relations based on a matching condition?",
            "options": ["A. Projection", "B. Selection", "C. Join", "D. Union"],
            "correctAnswer": 2,
            "explanation": "Join pairs related tuples from two tables using a join predicate.",
            "topic": "SQL Queries & Joins",
        },
        {
            "question": "Which condition defines Boyce-Codd Normal Form (BCNF)?",
            "options": [
                "A. Every determinant must be a superkey",
                "B. No repeating groups exist",
                "C. Only integer primary keys are allowed",
                "D. Every table must have at least two foreign keys",
            ],
            "correctAnswer": 0,
            "explanation": "In BCNF, for every non-trivial functional dependency X -> Y, X must be a superkey.",
            "topic": "Functional Dependencies",
        },
        {
            "question": "Which SQL clause is used to filter grouped aggregate results?",
            "options": ["A. WHERE", "B. ORDER BY", "C. HAVING", "D. DISTINCT"],
            "correctAnswer": 2,
            "explanation": "WHERE filters rows before grouping, whereas HAVING filters groups created by GROUP BY.",
            "topic": "SQL Queries & Joins",
        },
    ],
    "Machine Learning": [
        {
            "question": "What happens when a model fits training noise too closely and performs poorly on unseen data?",
            "options": ["A. Underfitting", "B. Overfitting", "C. Normalization", "D. Regularization"],
            "correctAnswer": 1,
            "explanation": "Overfitting occurs when a model has high variance and memorizes training quirks rather than general patterns.",
            "topic": "Supervised Learning Models",
        },
        {
            "question": "Which optimization algorithm iteratively updates weights in the opposite direction of the loss gradient?",
            "options": ["A. K-Means", "B. Principal Component Analysis", "C. Gradient Descent", "D. Naive Bayes"],
            "correctAnswer": 2,
            "explanation": "Gradient Descent minimizes a differentiable loss function by stepping against its gradient.",
            "topic": "Optimization",
        },
        {
            "question": "Which metric balances Precision and Recall via their harmonic mean?",
            "options": ["A. Accuracy", "B. F1 Score", "C. Mean Squared Error", "D. R-Squared"],
            "correctAnswer": 1,
            "explanation": "The F1 score is 2 * (Precision * Recall) / (Precision + Recall).",
            "topic": "Model Evaluation",
        },
    ],
    "Computer Networks": [
        {
            "question": "Which OSI layer is responsible for end-to-end reliable transport and flow control?",
            "options": ["A. Network Layer", "B. Data Link Layer", "C. Transport Layer", "D. Physical Layer"],
            "correctAnswer": 2,
            "explanation": "The Transport layer (Layer 4, e.g., TCP) provides reliable end-to-end delivery and flow/congestion control.",
            "topic": "OSI & Transport Layer",
        },
        {
            "question": "Which protocol resolves human-readable domain names into IP addresses?",
            "options": ["A. ARP", "B. DNS", "C. ICMP", "D. DHCP"],
            "correctAnswer": 1,
            "explanation": "Domain Name System (DNS) translates domain names like example.com to IP addresses.",
            "topic": "Application Protocols",
        },
    ],
}


def _build_mcq(
    q_id: int,
    question: str,
    correct_text: str,
    distractors: list[str],
    explanation: str,
    topic: str,
    rng: random.Random,
) -> dict:
    clean_correct = correct_text.strip().rstrip(".")
    picked_wrong: list[str] = []
    seen_lower = {clean_correct.lower()}
    for d in distractors:
        dc = d.strip().rstrip(".")
        if dc and dc.lower() not in seen_lower and len(dc) >= 2:
            seen_lower.add(dc.lower())
            picked_wrong.append(dc)
        if len(picked_wrong) == 3:
            break

    generic_backup = [
        "None of the concepts described in this module",
        "An unrelated structural component",
        "A manual unindexed fallback procedure",
    ]
    for gb in generic_backup:
        if len(picked_wrong) >= 3:
            break
        if gb.lower() not in seen_lower:
            picked_wrong.append(gb)

    all_opts = picked_wrong[:3] + [clean_correct]
    rng.shuffle(all_opts)
    correct_idx = all_opts.index(clean_correct)
    letters = ["A", "B", "C", "D"]
    formatted = [f"{letters[i]}. {opt}" for i, opt in enumerate(all_opts)]
    return {
        "id": q_id,
        "question": question,
        "options": formatted,
        "correctAnswer": correct_idx,
        "explanation": explanation,
        "topic": topic,
    }


def _verb_question_phrase(verb: str) -> str:
    v = verb.lower()
    if v in {"is", "was"}:
        return "best describes"
    if v in {"are", "were"}:
        return "best describe"
    if v in {"means", "refers to", "defines", "describes", "represents"}:
        return "refers to"
    return f"specifically {v}"


def enhance_topic_with_llm(filename: str, full_text: str, base_meta: dict) -> dict:
    """Use LLM when configured to extract clean academic topic name, overview, concepts, and terms."""
    if not (settings.gemini_api_key or settings.openai_api_key):
        return base_meta

    llm_raw = _call_llm_text(
        system_instruction=(
            "Return ONLY a valid JSON object with keys: "
            "\"name\" (short clear topic title, 2-6 words), "
            "\"subject\" (academic subject name), "
            "\"overview\" (2-sentence summary of the notes), "
            "\"keyConcepts\" (array of 4-6 clear concept titles), "
            "\"importantTerms\" (array of 5-8 key technical terms)."
        ),
        prompt=f"Filename: {filename}\n\nNotes excerpt:\n{full_text[:5000]}",
    )
    if not llm_raw:
        return base_meta

    try:
        parsed = _extract_json_block(llm_raw)
        if isinstance(parsed, dict):
            updated = dict(base_meta)
            if parsed.get("name"):
                updated["name"] = str(parsed["name"])[:80]
            if parsed.get("subject"):
                updated["subject"] = str(parsed["subject"])[:80]
            if parsed.get("overview"):
                updated["overview"] = str(parsed["overview"])[:300]
            if isinstance(parsed.get("keyConcepts"), list) and parsed["keyConcepts"]:
                updated["keyConcepts"] = [str(x) for x in parsed["keyConcepts"][:6]]
                updated["topicsCount"] = len(updated["keyConcepts"])
            if isinstance(parsed.get("importantTerms"), list) and parsed["importantTerms"]:
                updated["importantTerms"] = [str(x) for x in parsed["importantTerms"][:8]]
            return updated
    except Exception:
        pass
    return base_meta


def generate_quiz_questions(
    subject: str,
    topic: str,
    difficulty: str,
    question_count: int,
    chunks: list[dict],
) -> list[dict]:
    if chunks:
        context = "\n\n".join(c["content"] for c in chunks[:8])
        llm_raw = _call_llm_text(
            system_instruction=(
                "You are an expert professor writing a multiple-choice quiz strictly from the student's notes. "
                "Return ONLY valid JSON: an array of quiz question objects. Each object must have: "
                "\"question\" (a clear, conceptual question focusing on a specific topic from the notes—never include raw '#' markers or broken fragments), "
                "\"options\" (array of exactly 4 plausible, concise options prefixed with 'A. ', 'B. ', 'C. ', 'D. '), "
                "\"correctAnswer\" (integer 0-3), "
                "\"explanation\" (1-2 sentences explaining why the answer is right), and "
                "\"topic\" (specific subtopic name from the notes)."
            ),
            prompt=(
                f"Generate {question_count} {difficulty}-difficulty multiple-choice questions on "
                f"subject '{subject}' and topic '{topic}' based on these study notes:\n\n{context}"
            ),
        )
        if llm_raw:
            try:
                parsed = _extract_json_block(llm_raw)
                if isinstance(parsed, list) and len(parsed) > 0:
                    normalized = []
                    for idx, q in enumerate(parsed[:question_count], start=1):
                        normalized.append(
                            {
                                "id": idx,
                                "question": q["question"],
                                "options": q["options"][:4],
                                "correctAnswer": int(q["correctAnswer"]),
                                "explanation": q.get("explanation", "Review your uploaded notes for this concept."),
                                "topic": q.get("topic", topic),
                            }
                        )
                    return normalized
            except Exception:
                pass

        items, term_pool, predicate_pool = _extract_study_items(chunks)
        seed_val = int(hashlib.md5(f"{subject}:{topic}:{len(chunks)}".encode()).hexdigest()[:8], 16)
        rng = random.Random(seed_val)
        generated: list[dict] = []
        used_questions: set[str] = set()

        def cap_first(text: str) -> str:
            return text[0].upper() + text[1:] if text else text

        # 1. Definition & Verb items -> alternate between "What is X?" (predicate options) and "Which concept ...?" (term options)
        structured_items = [it for it in items if it["kind"] in ("colon", "verb")]
        for idx, it in enumerate(structured_items):
            if len(generated) >= question_count:
                break
            term = it["term"]
            verb = it["verb"]
            pred = it["predicate"]
            ask_term = (idx % 2 == 1) and len(term_pool) >= 4

            if ask_term:
                if it["kind"] == "colon" or verb.lower() in {"is", "are", "was", "were", "means", "refers to"}:
                    q_text = f"Which concept or term from your {subject} notes is defined as: \"{pred}\"?"
                else:
                    q_text = f"Which concept in {subject} {verb} {pred}?"
                distractors = [t for t in term_pool if t.lower() != term.lower()]
                rng.shuffle(distractors)
                if q_text.lower() not in used_questions:
                    used_questions.add(q_text.lower())
                    generated.append(
                        _build_mcq(
                            q_id=len(generated) + 1,
                            question=q_text,
                            correct_text=term,
                            distractors=distractors,
                            explanation=f"From {it['doc_name']} (Page {it['page']}): {it['sentence']}",
                            topic=topic or subject,
                            rng=rng,
                        )
                    )
            else:
                if it["kind"] == "colon" or verb.lower() in {"is", "are", "was", "were"}:
                    q_text = f"According to your notes, what is {term}?"
                elif verb.lower() in {"means", "refers to", "defines", "describes", "represents"}:
                    q_text = f"What does {term} refer to in {subject}?"
                else:
                    base_verb = verb[:-2] if verb.endswith("es") and verb[:-2].endswith(("s", "x", "z", "ch", "sh")) else (verb[:-1] if verb.endswith("s") else verb)
                    q_text = f"According to your notes, what does {term} {base_verb}?"

                correct_opt = cap_first(pred) if it["kind"] == "colon" or verb.lower() in {"is", "are", "was", "were", "means", "refers to"} else cap_first(f"It {verb} {pred}")
                distractors = [cap_first(p) for p in predicate_pool if p.lower() != pred.lower()]
                rng.shuffle(distractors)
                if q_text.lower() not in used_questions and len(distractors) >= 1:
                    used_questions.add(q_text.lower())
                    generated.append(
                        _build_mcq(
                            q_id=len(generated) + 1,
                            question=q_text,
                            correct_text=correct_opt,
                            distractors=distractors,
                            explanation=f"From {it['doc_name']} (Page {it['page']}): {it['sentence']}",
                            topic=topic or subject,
                            rng=rng,
                        )
                    )

        # 2. Cloze / Fill-in-the-blank from factual items when more questions are needed
        for it in items:
            if len(generated) >= question_count:
                break
            term = it["term"]
            sent = it["sentence"]
            if term and term in sent and len(term_pool) >= 4:
                blanked = sent.replace(term, "______", 1)
                q_text = f"Fill in the blank based on your study notes:\n\"{blanked}\""
                if q_text.lower() in used_questions:
                    continue
                distractors = [t for t in term_pool if t.lower() != term.lower()]
                rng.shuffle(distractors)
                used_questions.add(q_text.lower())
                generated.append(
                    _build_mcq(
                        q_id=len(generated) + 1,
                        question=q_text,
                        correct_text=term,
                        distractors=distractors,
                        explanation=f"From {it['doc_name']} (Page {it['page']}): {sent}",
                        topic=topic or subject,
                        rng=rng,
                    )
                )

        # 3. Comprehension MCQ using distinct real predicates from notes if still short
        fact_items = [it for it in items if it["sentence"] not in {g["explanation"].split(": ", 1)[-1] for g in generated}]
        for it in fact_items:
            if len(generated) >= question_count:
                break
            sent = it["sentence"].rstrip(".")
            distractors = [cap_first(p) for p in predicate_pool if p.lower() != sent.lower()]
            if len(distractors) < 2:
                continue
            rng.shuffle(distractors)
            q_text = f"Which statement appears in {it['doc_name']} (Page {it['page']}) regarding {subject}?"
            if q_text.lower() in used_questions:
                continue
            used_questions.add(q_text.lower())
            generated.append(
                _build_mcq(
                    q_id=len(generated) + 1,
                    question=q_text,
                    correct_text=cap_first(sent),
                    distractors=distractors,
                    explanation=f"Verified from {it['doc_name']} (Page {it['page']}): {it['sentence']}",
                    topic=topic or subject,
                    rng=rng,
                )
            )

        if generated:
            return generated[:question_count]

    # Fallback bank when no documents are uploaded yet
    bank = FALLBACK_QUIZ_BANK.get(subject, [])
    if not bank:
        bank = [q for qs in FALLBACK_QUIZ_BANK.values() for q in qs]
    result = []
    for i in range(min(question_count, len(bank))):
        item = dict(bank[i])
        item["id"] = i + 1
        result.append(item)
    return result


def generate_flashcards_from_context(
    subject: str,
    count: int,
    chunks: list[dict],
) -> list[dict]:
    if chunks:
        context = "\n\n".join(c["content"] for c in chunks[:8])
        llm_raw = _call_llm_text(
            system_instruction=(
                "You are an expert tutor creating active-recall study flashcards from the student's notes. "
                "Return ONLY valid JSON: an array of flashcard objects with keys "
                "\"subject\" (string), "
                "\"front\" (a clear, specific study question about a concept, output, or syntax from the notes), and "
                "\"back\" (a crisp, accurate answer/explanation)."
            ),
            prompt=f"Create {count} active-recall flashcards for '{subject}' from these study notes:\n\n{context}",
        )
        if llm_raw:
            try:
                parsed = _extract_json_block(llm_raw)
                if isinstance(parsed, list) and parsed:
                    return [
                        {
                            "subject": item.get("subject", subject),
                            "front": item["front"],
                            "back": item["back"],
                        }
                        for item in parsed[:count]
                    ]
            except Exception:
                pass

        items, term_pool, _ = _extract_study_items(chunks)
        cards: list[dict] = []
        seen_fronts: set[str] = set()

        for it in items:
            if len(cards) >= count:
                break
            term = it["term"]
            verb = it["verb"].lower()
            pred = it["predicate"]
            sent = it["sentence"]

            if it["kind"] == "colon":
                front = f"What is {term}?"
                back = pred if pred.endswith(".") else f"{pred}."
            elif it["kind"] == "verb":
                if verb in {"is", "was"}:
                    front = f"What is {term}?"
                elif verb in {"are", "were"}:
                    front = f"What are {term}?"
                elif verb in {"means", "refers to", "defines", "describes", "represents"}:
                    front = f"Define {term}."
                else:
                    front = f"What is the role of {term}?"
                back = sent
            else:
                # Create a clean fill-in-the-blank or term-focus flashcard rather than a robotic template
                if term and term in sent:
                    front = f"Fill in the blank:\n{sent.replace(term, '______', 1)}"
                    back = f"{term} — {sent}"
                else:
                    continue

            if front.lower() not in seen_fronts:
                seen_fronts.add(front.lower())
                cards.append({"subject": subject, "front": front, "back": back})

        # Fallback: convert remaining clean facts into concise recall prompts
        if len(cards) < count:
            for it in items:
                if len(cards) >= count:
                    break
                sent = it["sentence"]
                words = sent.split()
                if len(words) < 6:
                    continue
                # Find a meaningful keyword to quiz on
                key_term = next((t for t in term_pool if t.lower() in sent.lower()), None)
                if key_term:
                    front = f"How does {key_term} work according to your notes?"
                    back = sent
                else:
                    front = f"Recall the key concept about: {' '.join(words[:5]).rstrip(',;:.')}..."
                    back = sent
                if front.lower() not in seen_fronts:
                    seen_fronts.add(front.lower())
                    cards.append({"subject": subject, "front": front, "back": back})

        if cards:
            return cards[:count]

    # Starter deck if no docs exist
    return [
        {
            "subject": subject if subject != "All" else "Study Techniques",
            "front": "What is Active Recall?",
            "back": "A learning method where you actively retrieve information from memory (e.g., via flashcards or practice tests) rather than passively re-reading notes.",
        },
        {
            "subject": subject if subject != "All" else "Study Techniques",
            "front": "How does Spaced Repetition improve retention?",
            "back": "Reviewing material at increasing intervals interrupts the forgetting curve and strengthens long-term memory consolidation.",
        },
        {
            "subject": subject if subject != "All" else "Database Management Systems",
            "front": "What is the purpose of Database Normalization?",
            "back": "To organize relational tables so data redundancy is minimized and insertion, update, and deletion anomalies are prevented.",
        },
    ][:count]


def generate_study_plan_data(
    exam_date_str: str,
    daily_hours: float,
    preference: str,
    topics: list[dict],
) -> dict:
    try:
        target_date = date.fromisoformat(exam_date_str)
        days_until = (target_date - date.today()).days
        num_days = max(3, min(days_until if days_until > 0 else 7, 14))
    except Exception:
        num_days = 7

    topic_names = [t["name"] for t in topics] if topics else [
        "Core Concepts Review",
        "Key Definitions & Theory",
        "Applied Problem Solving",
        "Active Recall Drills",
        "Practice Assessment",
    ]
    topic_subtopics = [t.get("keyConcepts", []) for t in topics]

    if topics:
        llm_raw = _call_llm_text(
            system_instruction=(
                "Return ONLY valid JSON object with keys: \"title\" (string), \"totalHours\" (number), "
                "and \"days\" (array of objects with dayNumber, dayName, subject, topics (string[]), "
                "duration (string), priority ('High'|'Medium'), completed (false))."
            ),
            prompt=(
                f"Create a {num_days}-day study plan ending before exam date {exam_date_str} with "
                f"{daily_hours} hours/day and '{preference}' strategy covering topics: "
                f"{json.dumps([{'name': t['name'], 'subject': t['subject'], 'concepts': t.get('keyConcepts', [])[:3]} for t in topics])}"
            ),
        )
        if llm_raw:
            try:
                parsed = _extract_json_block(llm_raw)
                if isinstance(parsed, dict) and isinstance(parsed.get("days"), list) and parsed["days"]:
                    return parsed
            except Exception:
                pass

    days: list[dict] = []
    for day_idx in range(1, num_days + 1):
        current_date = date.today() + timedelta(days=day_idx - 1)
        topic_idx = (day_idx - 1) % len(topic_names)
        subject_label = topic_names[topic_idx]

        if day_idx == num_days:
            focus = "Final Exam Readiness & Full Review"
            subtopics = ["Timed Mock Quiz", "Weak Concepts Sweep"]
            priority = "High"
        elif preference == "Revision-heavy":
            focus = f"{subject_label} — Active Recall"
            subtopics = (topic_subtopics[topic_idx][:2] if topic_idx < len(topic_subtopics) and topic_subtopics[topic_idx] else ["Flashcards Drill", "Summary Review"])
            priority = "High" if day_idx % 2 == 1 else "Medium"
        elif preference == "Exam-focused":
            focus = f"{subject_label} — High-Yield Practice"
            subtopics = (topic_subtopics[topic_idx][:2] if topic_idx < len(topic_subtopics) and topic_subtopics[topic_idx] else ["Exam Questions", "Problem Sets"])
            priority = "High"
        else:
            focus = subject_label
            subtopics = (topic_subtopics[topic_idx][:3] if topic_idx < len(topic_subtopics) and topic_subtopics[topic_idx] else ["Core Theory", "Practice Quiz"])
            priority = "High" if day_idx <= 2 or day_idx >= num_days - 1 else "Medium"

        days.append(
            {
                "dayNumber": day_idx,
                "dayName": f"Day {day_idx} ({current_date.strftime('%b %d')})",
                "subject": focus,
                "topics": subtopics,
                "duration": f"{daily_hours} hours",
                "priority": priority,
                "completed": False,
            }
        )

    return {
        "title": f"Your {num_days}-Day {preference} Study Schedule",
        "totalHours": round(daily_hours * num_days, 1),
        "days": days,
    }
