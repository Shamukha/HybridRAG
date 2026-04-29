#!/usr/bin/env python3
"""
RAG Pipeline Diagnostic — NO LLM required.

Tests every stage for each supported input type:
  parse → chunk → embed → Milvus upsert → Milvus search

Run from the project root:
    python test_pipeline.py
"""

from __future__ import annotations

import io
import json
import os
import sys
import time
from pathlib import Path

# ── Bootstrap: load .env and fix import path ───────────────────────────────────
ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT))

env_path = ROOT / ".env"
if env_path.exists():
    for line in env_path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        os.environ.setdefault(key.strip(), val.strip())

# ── ANSI colour helpers ────────────────────────────────────────────────────────
GREEN  = "\033[92m"
RED    = "\033[91m"
YELLOW = "\033[93m"
CYAN   = "\033[96m"
BOLD   = "\033[1m"
RESET  = "\033[0m"

def ok(msg: str)   -> None: print(f"  {GREEN}✓{RESET}  {msg}")
def fail(msg: str) -> None: print(f"  {RED}✗{RESET}  {msg}")
def info(msg: str) -> None: print(f"  {CYAN}·{RESET}  {msg}")
def section(title: str) -> None:
    print(f"\n{BOLD}{YELLOW}{'━'*60}{RESET}")
    print(f"{BOLD}{YELLOW}  {title}{RESET}")
    print(f"{BOLD}{YELLOW}{'━'*60}{RESET}")

PASS = 0
FAIL = 0
FAKE_USER_ID = 999_999
FAKE_DOC_BASE = 800_000   # base doc id; incremented per test


# ── Sample file builders ───────────────────────────────────────────────────────

def make_txt() -> bytes:
    return b"""Introduction to Machine Learning

Machine learning is a subset of artificial intelligence that enables
systems to learn and improve from experience without being explicitly
programmed.

Types of Machine Learning:
Supervised Learning uses labelled training data to build predictive
models. Common algorithms include linear regression, decision trees,
and neural networks.

Unsupervised Learning finds hidden patterns in data without labels.
Clustering (K-means) and dimensionality reduction (PCA) are examples.

Reinforcement Learning trains agents to make sequential decisions by
rewarding desired behaviours and penalising undesired ones.

Applications range from image recognition and natural language
processing to recommendation systems and autonomous vehicles.
"""


def make_csv() -> bytes:
    return b"""product,category,price,units_sold,revenue
Laptop Pro,Electronics,1299.99,450,584995.50
Wireless Mouse,Electronics,29.99,3200,95968.00
Office Chair,Furniture,349.00,780,272220.00
Standing Desk,Furniture,599.99,340,203996.60
Noise Headphones,Electronics,249.00,1500,373500.00
Ergonomic Keyboard,Electronics,89.99,2100,188979.00
Monitor 4K,Electronics,799.00,620,495380.00
Webcam HD,Electronics,79.99,1800,143982.00
"""


def make_json() -> bytes:
    data = {
        "company": "Acme Corp",
        "founded": 1995,
        "products": [
            {"id": 1, "name": "Widget A", "price": 9.99, "in_stock": True},
            {"id": 2, "name": "Gadget B", "price": 49.99, "in_stock": False},
            {"id": 3, "name": "Doohickey C", "price": 24.99, "in_stock": True},
        ],
        "employees": 1200,
        "headquarters": {"city": "San Francisco", "state": "CA", "country": "USA"},
        "revenue_2023_usd": 45_000_000,
    }
    return json.dumps(data, indent=2).encode()


def make_xml() -> bytes:
    return b"""<?xml version="1.0" encoding="UTF-8"?>
<catalog>
  <book id="bk001">
    <author>Gambardella, Matthew</author>
    <title>XML Developer Guide</title>
    <genre>Computer</genre>
    <price>44.95</price>
    <publish_date>2000-10-01</publish_date>
    <description>
      An in-depth look at creating applications with XML, covering
      namespaces, schemas, XSLT, and more.
    </description>
  </book>
  <book id="bk002">
    <author>Ralls, Kim</author>
    <title>Midnight Rain</title>
    <genre>Fantasy</genre>
    <price>5.95</price>
    <publish_date>2000-12-16</publish_date>
    <description>
      A former architect battles corporate zombies, an evil sorceress,
      and her own childhood to become queen of the world.
    </description>
  </book>
</catalog>
"""


def make_docx() -> bytes:
    import docx as python_docx  # type: ignore
    doc = python_docx.Document()
    doc.add_heading("Quarterly Business Report — Q3 2024", level=1)
    doc.add_paragraph(
        "This report summarises the key performance indicators and financial "
        "results for the third quarter of fiscal year 2024."
    )
    doc.add_heading("Executive Summary", level=2)
    doc.add_paragraph(
        "Revenue grew 18 % year-over-year, driven primarily by strong SaaS "
        "subscription renewals and the successful launch of the Enterprise tier. "
        "Operating expenses were kept flat through headcount optimisation."
    )
    doc.add_heading("Sales Performance", level=2)
    doc.add_paragraph(
        "The sales team closed 312 new accounts this quarter with an average "
        "contract value of USD 42,000. The pipeline entering Q4 stands at "
        "USD 28 million, a 35 % increase over the same period last year."
    )
    doc.add_heading("Product Updates", level=2)
    doc.add_paragraph(
        "Version 4.2 shipped in August, introducing the AI-assisted analytics "
        "dashboard and real-time collaboration features. Customer satisfaction "
        "scores improved from 7.4 to 8.1 on a 10-point scale."
    )
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def make_pdf() -> bytes:
    """Create a minimal PDF using PyMuPDF (fitz) which is already a dependency."""
    import fitz  # type: ignore
    doc = fitz.open()
    page = doc.new_page()
    text = (
        "Deep Learning Fundamentals\n\n"
        "Deep learning is a branch of machine learning based on artificial "
        "neural networks with many layers (deep architectures). These models "
        "excel at learning hierarchical representations of data.\n\n"
        "Convolutional Neural Networks (CNNs) are designed for grid-like data "
        "such as images. They use convolutional layers to detect local patterns, "
        "pooling layers to reduce spatial dimensions, and fully connected layers "
        "for classification.\n\n"
        "Recurrent Neural Networks (RNNs) and their variants (LSTMs, GRUs) "
        "handle sequential data like text and time series by maintaining hidden "
        "state across time steps.\n\n"
        "Transformer architectures, introduced in 'Attention Is All You Need', "
        "rely on self-attention mechanisms and have become the foundation for "
        "large language models such as GPT and BERT.\n\n"
        "Training deep networks requires large labelled datasets, significant "
        "compute (GPUs/TPUs), and careful regularisation to avoid overfitting."
    )
    page.insert_text((50, 72), text, fontsize=11, fontname="helv")
    buf = io.BytesIO()
    doc.save(buf)
    doc.close()
    return buf.getvalue()


# ── Core test helpers ──────────────────────────────────────────────────────────

def test_parse(content: bytes, filename: str, content_type: str | None = None) -> str | None:
    global PASS, FAIL
    try:
        from app.services.parser_service import parse_bytes
        text = parse_bytes(content, filename, content_type)
        if not text or not text.strip():
            fail(f"Parsed empty text from {filename}")
            FAIL += 1
            return None
        ok(f"Parsed  {len(text):>6,} chars  ←  {filename}")
        PASS += 1
        return text
    except Exception as exc:
        fail(f"Parse failed [{filename}]: {exc}")
        FAIL += 1
        return None


def test_parse_url(url: str) -> str | None:
    global PASS, FAIL
    try:
        from app.services.parser_service import parse_url
        text = parse_url(url)
        if not text or not text.strip():
            fail(f"Parsed empty text from URL: {url}")
            FAIL += 1
            return None
        ok(f"Parsed  {len(text):>6,} chars  ←  {url}")
        PASS += 1
        return text
    except Exception as exc:
        fail(f"URL parse failed [{url}]: {exc}")
        FAIL += 1
        return None


def test_chunk(text: str, source_name: str) -> list | None:
    global PASS, FAIL
    try:
        from app.rag.chunking import build_chunks
        chunks = build_chunks(text, {"filename": source_name, "page_number": 0})
        if not chunks:
            fail(f"No chunks produced for {source_name}")
            FAIL += 1
            return None
        ok(f"Chunked {len(chunks):>3} chunks                  ←  {source_name}")
        PASS += 1
        return chunks
    except Exception as exc:
        fail(f"Chunk failed [{source_name}]: {exc}")
        FAIL += 1
        return None


def test_embed(chunks: list, source_name: str) -> list[list[float]] | None:
    global PASS, FAIL
    try:
        from app.rag.embeddings import embed_texts
        texts = [c.text for c in chunks]
        t0 = time.perf_counter()
        vectors = embed_texts(texts)
        elapsed = time.perf_counter() - t0
        if not vectors or len(vectors) != len(texts):
            fail(f"Embedding count mismatch for {source_name}")
            FAIL += 1
            return None
        dim = len(vectors[0])
        ok(f"Embedded {len(vectors):>3} vectors  dim={dim}  {elapsed:.2f}s  ←  {source_name}")
        PASS += 1
        return vectors
    except Exception as exc:
        fail(f"Embed failed [{source_name}]: {exc}")
        FAIL += 1
        return None


def test_milvus_upsert(vectors: list[list[float]], chunks: list, doc_id: int, source_name: str) -> bool:
    global PASS, FAIL
    try:
        from app.rag.vector_store import MilvusVectorStore
        store = MilvusVectorStore()
        payloads = [
            {
                "document_id": doc_id,
                "owner_user_id": FAKE_USER_ID,
                "allowed_roles": ["admin", "manager", "analyst", "viewer"],
                "filename": source_name,
                "section_name": c.meta.get("section_name", ""),
                "page_number": c.meta.get("page_number", 0),
                "content": c.text,
            }
            for c in chunks
        ]
        ids = store.upsert(vectors, payloads)
        ok(f"Upserted {len(ids):>3} vectors  doc_id={doc_id}  ←  {source_name}")
        PASS += 1
        return True
    except Exception as exc:
        fail(f"Milvus upsert failed [{source_name}]: {exc}")
        FAIL += 1
        return False


def test_milvus_search(query: str) -> bool:
    global PASS, FAIL
    try:
        from app.rag.embeddings import embed_query
        from app.rag.vector_store import MilvusVectorStore
        store = MilvusVectorStore()
        q_vec = embed_query(query)
        results = store.search(
            query_vector=q_vec,
            limit=5,
            user_id=FAKE_USER_ID,
            user_role="admin",
        )
        if not results:
            fail(f"Search returned no results for: '{query}'")
            FAIL += 1
            return False
        ok(f"Search returned {len(results)} hits for: '{query}'")
        for i, hit in enumerate(results[:3], 1):
            score = hit["score"]
            snippet = hit["content"][:80].replace("\n", " ")
            info(f"  [{i}] score={score:.4f}  file={hit['filename']}  text='{snippet}…'")
        PASS += 1
        return True
    except Exception as exc:
        fail(f"Milvus search failed: {exc}")
        FAIL += 1
        return False


def test_milvus_cleanup(doc_ids: list[int]) -> None:
    try:
        from app.rag.vector_store import MilvusVectorStore
        store = MilvusVectorStore()
        for doc_id in doc_ids:
            store.delete_by_document(doc_id)
        ok(f"Cleaned up {len(doc_ids)} test documents from Milvus")
    except Exception as exc:
        print(f"  {YELLOW}⚠{RESET}  Cleanup warning: {exc}")


# ── Full per-source pipeline ───────────────────────────────────────────────────

def run_source(label: str, content: bytes, filename: str, content_type: str, doc_id: int) -> int | None:
    """
    Parse → Chunk → Embed → Milvus upsert.
    Returns doc_id if stored, else None.
    """
    print(f"\n  {BOLD}[{label}]{RESET}")
    text = test_parse(content, filename, content_type)
    if text is None:
        return None
    chunks = test_chunk(text, filename)
    if chunks is None:
        return None
    vectors = test_embed(chunks, filename)
    if vectors is None:
        return None
    stored = test_milvus_upsert(vectors, chunks, doc_id, filename)
    return doc_id if stored else None


# ── Main ───────────────────────────────────────────────────────────────────────

def main() -> None:
    global PASS, FAIL

    section("STAGE 0 — Infrastructure connectivity")

    # Milvus
    try:
        from pymilvus import connections, utility
        connections.connect(
            host=os.environ.get("MILVUS_HOST", "localhost"),
            port=int(os.environ.get("MILVUS_PORT", 19530)),
        )
        ok("Milvus connected")
        PASS += 1
    except Exception as exc:
        fail(f"Milvus connection failed: {exc}")
        FAIL += 1

    # Embedding model (loads once; first call is slow)
    section("STAGE 1 — Embedding model warm-up")
    try:
        from app.rag.embeddings import embed_texts
        t0 = time.perf_counter()
        v = embed_texts(["warm-up sentence"])
        elapsed = time.perf_counter() - t0
        ok(f"Embedding model loaded  dim={len(v[0])}  ({elapsed:.1f}s)")
        PASS += 1
    except Exception as exc:
        fail(f"Embedding model failed to load: {exc}")
        FAIL += 1
        print(f"\n{RED}Cannot continue without embeddings. Exiting.{RESET}")
        sys.exit(1)

    # ── Stage 2: Parse + chunk + embed + store per file type ──────────────────
    section("STAGE 2 — Parse → Chunk → Embed → Milvus upsert (per file type)")

    stored_doc_ids: list[int] = []
    tests = [
        ("Plain Text",  make_txt(),  "ml_overview.txt",  "text/plain"),
        ("CSV",         make_csv(),  "sales_data.csv",   "text/csv"),
        ("JSON",        make_json(), "company_data.json","application/json"),
        ("XML",         make_xml(),  "catalog.xml",      "application/xml"),
        ("DOCX",        make_docx(), "q3_report.docx",   "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
        ("PDF",         make_pdf(),  "deep_learning.pdf","application/pdf"),
    ]

    for idx, (label, content, filename, ctype) in enumerate(tests):
        doc_id = FAKE_DOC_BASE + idx
        result = run_source(label, content, filename, ctype, doc_id)
        if result is not None:
            stored_doc_ids.append(result)

    # ── Stage 3: URL ingestion ─────────────────────────────────────────────────
    section("STAGE 3 — URL parsing → Chunk → Embed → Milvus upsert")

    url_tests = [
        ("Wikipedia: Machine Learning",
         "https://en.wikipedia.org/wiki/Machine_learning",
         "wikipedia_ml.txt"),
        ("Python docs: asyncio",
         "https://docs.python.org/3/library/asyncio.html",
         "python_asyncio.txt"),
    ]

    for label, url, fake_filename in url_tests:
        print(f"\n  {BOLD}[{label}]{RESET}")
        text = test_parse_url(url)
        if text is None:
            continue
        chunks = test_chunk(text, fake_filename)
        if chunks is None:
            continue
        vectors = test_embed(chunks, fake_filename)
        if vectors is None:
            continue
        doc_id = FAKE_DOC_BASE + 10 + len(stored_doc_ids)
        stored = test_milvus_upsert(vectors, chunks, doc_id, fake_filename)
        if stored:
            stored_doc_ids.append(doc_id)

    # ── Stage 4: Semantic retrieval ────────────────────────────────────────────
    section("STAGE 4 — Semantic retrieval (Milvus search)")

    queries = [
        "What are the types of machine learning?",
        "What were the quarterly sales results?",
        "How does a convolutional neural network work?",
        "What products are available in the catalog?",
        "How does asyncio work in Python?",
    ]

    for q in queries:
        test_milvus_search(q)

    # ── Stage 5: Cleanup ───────────────────────────────────────────────────────
    section("STAGE 5 — Cleanup")
    if stored_doc_ids:
        test_milvus_cleanup(stored_doc_ids)
    else:
        info("Nothing to clean up")

    # ── Summary ───────────────────────────────────────────────────────────────
    total = PASS + FAIL
    section("SUMMARY")
    print(f"  {GREEN}{PASS}{RESET} / {total} checks passed", end="")
    if FAIL:
        print(f"   {RED}({FAIL} failed){RESET}")
    else:
        print(f"   {GREEN}— all good!{RESET}")
    print()

    if stored_doc_ids:
        print(f"  {GREEN}✓{RESET}  Pipeline is healthy. When your Databricks token arrives,")
        print(f"      plug it into .env as DATABRICKS_TOKEN and the LLM layer")
        print(f"      will slot straight in — everything upstream is working.")
    else:
        print(f"  {RED}✗{RESET}  No documents were stored. Check error messages above.")

    sys.exit(0 if FAIL == 0 else 1)


if __name__ == "__main__":
    main()
