from dataclasses import dataclass
from pathlib import Path
import re
from docx import Document as DocxDocument
from pptx import Presentation
from pypdf import PdfReader


@dataclass
class ParsedDocument:
    file_type: str
    pages: int
    sections: list[tuple[int, str]]
    full_text: str
    preview: str
    subject_guess: str


SUBJECT_KEYWORDS = {
    "Database Management Systems": [
        "database", "dbms", "sql", "normalization", "bcnf", "1nf", "2nf", "3nf",
        "relational", "foreign key", "primary key", "transaction", "acid", "schema",
    ],
    "Machine Learning": [
        "machine learning", "regression", "classification", "neural", "gradient descent",
        "overfitting", "supervised", "unsupervised", "random forest", "svm", "clustering",
    ],
    "Artificial Intelligence": [
        "artificial intelligence", "heuristic", "search algorithm", "a*", "minimax",
        "knowledge graph", "reasoning", "agent", "nlp", "transformer", "llm",
    ],
    "Computer Networks": [
        "tcp", "udp", "osi", "ip address", "routing", "http", "dns", "subnet",
        "packet", "network layer", "transport layer", "congestion",
    ],
    "Operating Systems": [
        "operating system", "process", "thread", "deadlock", "scheduling", "semaphore",
        "mutex", "virtual memory", "paging", "kernel", "cpu",
    ],
    "Data Structures & Algorithms": [
        "algorithm", "binary tree", "graph", "dynamic programming", "linked list",
        "stack", "queue", "hash table", "time complexity", "big o", "sorting",
    ],
    "Full Stack Development": [
        "react", "javascript", "typescript", "api", "rest", "frontend", "backend",
        "html", "css", "node", "fastapi", "authentication", "jwt",
    ],
    "Python Programming": [
        "python", "list comprehension", "dictionary", "tuple", "def ", "lambda",
        "enumerate", "print(", "len(", "for ", "in range", "set comprehension",
    ],
}


def guess_subject(filename: str, text: str) -> str:
    combined = f"{filename} {text[:4000]}".lower()
    best_subject = ""
    best_hits = 0
    for subject, keywords in SUBJECT_KEYWORDS.items():
        hits = sum(1 for kw in keywords if kw in combined)
        if hits > best_hits:
            best_hits = hits
            best_subject = subject
    if best_hits >= 1:
        return best_subject

    stem = Path(filename).stem
    cleaned = re.sub(r"[_\-]+", " ", stem).strip()
    return cleaned.title() if cleaned else "General Study Material"


def clean_text(text: str) -> str:
    text = text.replace("\x00", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def parse_document(file_path: Path, original_filename: str) -> ParsedDocument:
    ext = Path(original_filename).suffix.lower().lstrip(".")
    file_type = ext.upper() if ext else "TXT"
    sections: list[tuple[int, str]] = []

    if ext == "pdf":
        reader = PdfReader(str(file_path))
        for idx, page in enumerate(reader.pages, start=1):
            page_text = clean_text(page.extract_text() or "")
            if page_text:
                sections.append((idx, page_text))
        pages = max(len(reader.pages), 1)
    elif ext == "docx":
        doc = DocxDocument(str(file_path))
        paragraphs = [clean_text(p.text) for p in doc.paragraphs if clean_text(p.text)]
        for table in doc.tables:
            for row in table.rows:
                row_text = " | ".join(clean_text(cell.text) for cell in row.cells if clean_text(cell.text))
                if row_text:
                    paragraphs.append(row_text)
        # Group paragraphs into ~1500-char virtual pages
        current_buf: list[str] = []
        current_len = 0
        page_num = 1
        for para in paragraphs:
            current_buf.append(para)
            current_len += len(para)
            if current_len >= 1500:
                sections.append((page_num, "\n".join(current_buf)))
                page_num += 1
                current_buf = []
                current_len = 0
        if current_buf:
            sections.append((page_num, "\n".join(current_buf)))
        pages = max(len(sections), 1)
    elif ext == "pptx":
        prs = Presentation(str(file_path))
        for idx, slide in enumerate(prs.slides, start=1):
            texts: list[str] = []
            for shape in slide.shapes:
                if shape.has_text_frame:
                    t = clean_text(shape.text_frame.text)
                    if t:
                        texts.append(t)
                if shape.has_table:
                    for row in shape.table.rows:
                        r_text = " | ".join(clean_text(c.text) for c in row.cells if clean_text(c.text))
                        if r_text:
                            texts.append(r_text)
            if texts:
                sections.append((idx, "\n".join(texts)))
        pages = max(len(prs.slides), 1)
    else:
        raw_bytes = file_path.read_bytes()
        try:
            raw_text = raw_bytes.decode("utf-8")
        except UnicodeDecodeError:
            raw_text = raw_bytes.decode("latin-1", errors="ignore")
        cleaned = clean_text(raw_text)
        if cleaned:
            chunk_size = 1800
            for idx, start in enumerate(range(0, len(cleaned), chunk_size), start=1):
                sections.append((idx, cleaned[start : start + chunk_size]))
        pages = max(len(sections), 1)

    full_text = "\n\n".join(sec_text for _, sec_text in sections).strip()
    if not full_text:
        full_text = (
            f"Uploaded file '{original_filename}' contained minimal extractable plain text "
            f"(e.g., scanned images or empty slides)."
        )
        sections = [(1, full_text)]

    preview = full_text[:700].strip()
    if len(full_text) > 700:
        preview += "..."

    subject_guess = guess_subject(original_filename, full_text)
    return ParsedDocument(
        file_type=file_type,
        pages=pages,
        sections=sections,
        full_text=full_text,
        preview=preview,
        subject_guess=subject_guess,
    )
