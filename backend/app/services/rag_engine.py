from collections import Counter
import math
import re
import sqlite3

STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "can", "could", "did", "do",
    "does", "for", "from", "had", "has", "have", "he", "her", "here", "his", "how",
    "i", "if", "in", "into", "is", "it", "its", "may", "might", "more", "most",
    "no", "not", "of", "on", "or", "our", "out", "over", "should", "so", "some",
    "such", "than", "that", "the", "their", "them", "then", "there", "these",
    "they", "this", "those", "through", "to", "under", "up", "use", "used", "using",
    "very", "was", "we", "were", "what", "when", "where", "which", "while", "who",
    "will", "with", "would", "you", "your", "about", "also", "been", "being",
    "between", "both", "but", "each", "other", "same", "shall", "since",
}


def tokenize(text: str) -> list[str]:
    tokens = re.findall(r"[a-zA-Z0-9][a-zA-Z0-9_\-]{1,}", text.lower())
    return [t for t in tokens if t not in STOPWORDS and not t.isdigit()]


def chunk_sections(
    sections: list[tuple[int, str]],
    chunk_size: int = 750,
    overlap: int = 120,
) -> list[tuple[int, int, str]]:
    """Return list of (chunk_index, page_number, content)."""
    chunks: list[tuple[int, int, str]] = []
    chunk_idx = 0

    for page_num, text in sections:
        text = text.strip()
        if not text:
            continue
        if len(text) <= chunk_size:
            chunks.append((chunk_idx, page_num, text))
            chunk_idx += 1
            continue

        start = 0
        while start < len(text):
            end = min(start + chunk_size, len(text))
            # Prefer breaking on sentence or whitespace boundary
            if end < len(text):
                boundary = max(
                    text.rfind(". ", start + chunk_size // 2, end),
                    text.rfind("\n", start + chunk_size // 2, end),
                    text.rfind(" ", start + chunk_size // 2, end),
                )
                if boundary > start:
                    end = boundary + 1
            piece = text[start:end].strip()
            if piece:
                chunks.append((chunk_idx, page_num, piece))
                chunk_idx += 1
            if end >= len(text):
                break
            start = max(end - overlap, start + 1)

    return chunks


def retrieve_relevant_chunks(
    db: sqlite3.Connection,
    user_id: str,
    query: str,
    top_k: int = 5,
    document_ids: list[str] | None = None,
) -> list[dict]:
    if document_ids:
        placeholders = ",".join("?" for _ in document_ids)
        rows = db.execute(
            f"SELECT id, document_id, doc_name, page_number, content FROM document_chunks "
            f"WHERE user_id = ? AND document_id IN ({placeholders})",
            (user_id, *document_ids),
        ).fetchall()
    else:
        rows = db.execute(
            "SELECT id, document_id, doc_name, page_number, content FROM document_chunks WHERE user_id = ?",
            (user_id,),
        ).fetchall()

    if not rows:
        return []

    query_tokens = tokenize(query)
    if not query_tokens:
        return [
            {
                "id": r["id"],
                "document_id": r["document_id"],
                "doc_name": r["doc_name"],
                "page_number": r["page_number"],
                "content": r["content"],
                "score": 0.5,
            }
            for r in rows[:top_k]
        ]

    doc_tokens_list = [tokenize(r["content"]) for r in rows]
    num_docs = len(rows)

    df: Counter[str] = Counter()
    for tokens in doc_tokens_list:
        df.update(set(tokens))

    def tfidf_vector(tokens: list[str]) -> dict[str, float]:
        tf = Counter(tokens)
        total = max(len(tokens), 1)
        vec: dict[str, float] = {}
        for term, count in tf.items():
            idf = math.log((num_docs + 1) / (df.get(term, 0) + 1)) + 1.0
            vec[term] = (count / total) * idf
        return vec

    q_vec = tfidf_vector(query_tokens)
    q_norm = math.sqrt(sum(v * v for v in q_vec.values())) or 1.0

    scored: list[tuple[float, sqlite3.Row]] = []
    query_lower = query.lower()
    for row, tokens in zip(rows, doc_tokens_list):
        d_vec = tfidf_vector(tokens)
        d_norm = math.sqrt(sum(v * v for v in d_vec.values())) or 1.0
        dot = sum(q_vec[t] * d_vec[t] for t in q_vec if t in d_vec)
        cosine = dot / (q_norm * d_norm)
        # Small boost for direct substring overlap
        phrase_boost = 0.15 if any(tok in row["content"].lower() for tok in query_tokens) else 0.0
        if len(query_lower) > 5 and query_lower in row["content"].lower():
            phrase_boost += 0.35
        scored.append((cosine + phrase_boost, row))

    scored.sort(key=lambda item: item[0], reverse=True)
    top = scored[:top_k]
    return [
        {
            "id": r["id"],
            "document_id": r["document_id"],
            "doc_name": r["doc_name"],
            "page_number": r["page_number"],
            "content": r["content"],
            "score": round(score, 4),
        }
        for score, r in top
    ]


def extract_topic_metadata(filename: str, full_text: str, subject: str) -> dict:
    """Extract key concepts and important terms locally from document text."""
    lines = [ln.strip() for ln in full_text.splitlines() if ln.strip()]
    candidate_concepts: list[str] = []

    for ln in lines:
        # Headings or short colon-delimited definitions make strong key concepts
        if 4 <= len(ln) <= 75 and not ln.endswith(".") and re.match(r"^[A-Z0-9]", ln):
            cleaned = re.sub(r"^[0-9.\-•*]+\s*", "", ln).strip(" :-")
            if 4 <= len(cleaned) <= 65 and cleaned not in candidate_concepts:
                candidate_concepts.append(cleaned)
        elif ":" in ln:
            head = ln.split(":", 1)[0].strip(" -•*")
            if 3 <= len(head) <= 55 and head not in candidate_concepts:
                candidate_concepts.append(head)
        if len(candidate_concepts) >= 6:
            break

    sentences = re.split(r"(?<=[.!?])\s+", full_text)
    if len(candidate_concepts) < 4:
        for sent in sentences:
            sent = sent.strip()
            if 25 <= len(sent) <= 120:
                short = sent[:75].rstrip(" ,;:") + ("..." if len(sent) > 75 else "")
                if short not in candidate_concepts:
                    candidate_concepts.append(short)
            if len(candidate_concepts) >= 5:
                break

    if not candidate_concepts:
        candidate_concepts = ["Core Definitions", "Fundamental Principles", "Applied Examples"]

    # Extract top domain terms by frequency + capitalized multi-word terms
    capitalized = re.findall(r"\b[A-Z][a-zA-Z0-9]{2,}(?:\s+[A-Z][a-zA-Z0-9]{2,})?\b", full_text)
    term_counts: Counter[str] = Counter()
    for phrase in capitalized:
        if phrase.lower() not in STOPWORDS and len(phrase) > 2:
            term_counts[phrase] += 2
    for tok in tokenize(full_text):
        if len(tok) >= 4:
            term_counts[tok.title()] += 1

    important_terms = [term for term, _ in term_counts.most_common(8)]
    if not important_terms:
        important_terms = ["Key Concept", "Summary", "Reference"]

    icon = "BookMarked"
    subj_lower = subject.lower()
    if "database" in subj_lower or "dbms" in subj_lower:
        icon = "Database"
    elif "machine learning" in subj_lower or "artificial intelligence" in subj_lower:
        icon = "Brain"
    elif "network" in subj_lower:
        icon = "Network"

    overview_sentences = [s.strip() for s in sentences if len(s.strip()) > 30][:2]
    overview = " ".join(overview_sentences)
    if not overview:
        overview = f"Extracted study module from {filename} under {subject}."
    if len(overview) > 220:
        overview = overview[:217].rstrip() + "..."

    topic_name = subject if subject != "General Study Material" else filename.rsplit(".", 1)[0].replace("_", " ").title()
    return {
        "name": topic_name,
        "subject": subject,
        "topicsCount": len(candidate_concepts),
        "progress": 20,
        "icon": icon,
        "overview": overview,
        "keyConcepts": candidate_concepts[:6],
        "importantTerms": important_terms[:8],
    }
