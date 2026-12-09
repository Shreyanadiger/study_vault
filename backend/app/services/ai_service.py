from datetime import date, timedelta
import json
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
        try:
            client = genai.Client(api_key=settings.gemini_api_key)
            full_prompt = f"{system_instruction}\n\n{prompt}".strip() if system_instruction else prompt
            resp = client.models.generate_content(
                model=settings.llm_model or "gemini-2.5-flash",
                contents=full_prompt,
            )
            text = getattr(resp, "text", None)
            if text and text.strip():
                return text.strip()
        except Exception:
            pass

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
                    "model": settings.llm_model if "gpt" in settings.llm_model else "gpt-4o-mini",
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
        except Exception:
            pass

    return None


def _extract_json_block(raw: str):
    cleaned = raw.strip()
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", cleaned)
    if fence:
        cleaned = fence.group(1).strip()
    return json.loads(cleaned)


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

    # Local grounded RAG synthesis fallback
    sentences: list[str] = []
    for chunk in chunks[:3]:
        for sent in re.split(r"(?<=[.!?])\s+", chunk["content"]):
            s = sent.strip()
            if len(s) >= 25 and s not in sentences:
                sentences.append(s)

    if response_style == "Simple":
        key_points = "\n".join(f"• {s}" for s in sentences[:3])
        answer = f"Quick summary from your notes for \"{query}\":\n\n{key_points or chunks[0]['content'][:350]}"
    elif response_style == "Detailed":
        excerpts = "\n\n".join(
            f"From {c['doc_name']} (Page {c['page_number']}):\n{c['content'][:420]}"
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


def generate_quiz_questions(
    subject: str,
    topic: str,
    difficulty: str,
    question_count: int,
    chunks: list[dict],
) -> list[dict]:
    if chunks:
        context = "\n\n".join(c["content"] for c in chunks[:6])
        llm_raw = _call_llm_text(
            system_instruction=(
                "Return ONLY valid JSON: an array of quiz question objects. Each object must have: "
                "\"question\" (string), \"options\" (array of 4 strings prefixed A., B., C., D.), "
                "\"correctAnswer\" (integer 0-3), \"explanation\" (string), and \"topic\" (string)."
            ),
            prompt=(
                f"Generate {question_count} {difficulty}-difficulty multiple-choice questions on "
                f"subject '{subject}' and topic '{topic}' grounded in these notes:\n\n{context}"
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

        # Local extractive MCQ generator from real document sentences
        generated: list[dict] = []
        pool_sentences: list[str] = []
        for c in chunks:
            for s in re.split(r"(?<=[.!?])\s+", c["content"]):
                s = re.sub(r"\s+", " ", s).strip()
                if 45 <= len(s) <= 190:
                    pool_sentences.append(s)

        # Build candidate key phrases for blanking / concept matching
        candidate_pairs: list[tuple[str, str]] = []
        for s in pool_sentences:
            match = re.match(r"^([A-Za-z0-9 \-]{3,35}?)\s+(?:is|are|refers to|means|defines)\s+(.+)$", s)
            if match:
                term, definition = match.group(1).strip(), match.group(2).strip()
                candidate_pairs.append((term, definition))

        distractor_terms = [t for t, _ in candidate_pairs] + [
            "Sequential Indexing",
            "Heuristic Approximation",
            "Static Partitioning",
            "Passive Repetition",
            "Linear Decomposition",
        ]

        for idx, (term, definition) in enumerate(candidate_pairs[:question_count], start=1):
            others = [d for d in distractor_terms if d.lower() != term.lower()][:3]
            while len(others) < 3:
                others.append(f"Concept Option {len(others) + 1}")
            correct_pos = idx % 4
            raw_opts = others[:correct_pos] + [term] + others[correct_pos:]
            letters = ["A", "B", "C", "D"]
            options = [f"{letters[i]}. {opt}" for i, opt in enumerate(raw_opts[:4])]
            generated.append(
                {
                    "id": idx,
                    "question": f"Which concept from your notes {definition.rstrip('.')}?",
                    "options": options,
                    "correctAnswer": correct_pos,
                    "explanation": f"From your study notes: {term} — {definition}",
                    "topic": topic or subject,
                }
            )

        # Fill remaining questions with statement-verification MCQs from actual chunks
        if len(generated) < question_count:
            for s in pool_sentences:
                if len(generated) >= question_count:
                    break
                if any(s in g["explanation"] for g in generated):
                    continue
                idx = len(generated) + 1
                correct_pos = idx % 4
                wrong = [
                    "It eliminates the need to verify core assumptions in practice.",
                    "It applies only when all underlying data structures are unindexed.",
                    "It prevents any form of structured decomposition or review.",
                ]
                raw_opts = wrong[:correct_pos] + [s] + wrong[correct_pos:]
                letters = ["A", "B", "C", "D"]
                generated.append(
                    {
                        "id": idx,
                        "question": f"According to your uploaded {subject} notes, which statement accurately describes a key point in {topic}?",
                        "options": [f"{letters[i]}. {opt}" for i, opt in enumerate(raw_opts[:4])],
                        "correctAnswer": correct_pos,
                        "explanation": f"Verified directly from your study notes: \"{s}\"",
                        "topic": topic or subject,
                    }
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
        context = "\n\n".join(c["content"] for c in chunks[:6])
        llm_raw = _call_llm_text(
            system_instruction=(
                "Return ONLY valid JSON: an array of flashcard objects with keys "
                "\"subject\" (string), \"front\" (concise question/prompt), and \"back\" (clear answer)."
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

        cards: list[dict] = []
        for c in chunks:
            for line in c["content"].splitlines():
                line = line.strip()
                if ":" in line and 12 <= len(line) <= 220:
                    front_part, back_part = line.split(":", 1)
                    front_part = front_part.strip(" -•*")
                    back_part = back_part.strip()
                    if 3 <= len(front_part) <= 60 and len(back_part) >= 12:
                        cards.append(
                            {
                                "subject": subject,
                                "front": f"What is {front_part}?",
                                "back": back_part,
                            }
                        )
                if len(cards) >= count:
                    break
            if len(cards) >= count:
                break

        if len(cards) < count:
            for c in chunks:
                for sent in re.split(r"(?<=[.!?])\s+", c["content"]):
                    sent = sent.strip()
                    match = re.match(r"^([A-Za-z0-9 \-]{3,40}?)\s+(?:is|are|refers to|means)\s+(.+)$", sent)
                    if match:
                        cards.append(
                            {
                                "subject": subject,
                                "front": f"Define: {match.group(1).strip()}",
                                "back": sent,
                            }
                        )
                    elif 45 <= len(sent) <= 200 and len(cards) < count:
                        words = sent.split()
                        topic_hint = " ".join(words[:4]).strip(",;:")
                        cards.append(
                            {
                                "subject": subject,
                                "front": f"Explain the key takeaway from {c['doc_name']} (Page {c['page_number']}) regarding \"{topic_hint}...\"",
                                "back": sent,
                            }
                        )
                    if len(cards) >= count:
                        break
                if len(cards) >= count:
                    break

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
