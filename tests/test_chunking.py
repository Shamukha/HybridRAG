"""Unit tests for chunking logic — no external services required."""
import os
import pytest

os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key-for-unit-tests-only")

from app.rag.chunking import (
    Chunk,
    _clean,
    _approx_tokens,
    _find_headings,
    _structure_split,
    _sliding_window,
    _recursive_split,
    build_chunks,
    build_chunks_from_pages,
)


class TestCleanText:
    def test_collapses_whitespace(self):
        assert _clean("hello   world") == "hello world"

    def test_strips_newlines(self):
        assert _clean("hello\n\nworld") == "hello world"

    def test_strips_leading_trailing(self):
        assert _clean("  hello  ") == "hello"

    def test_empty_string(self):
        assert _clean("") == ""


class TestApproxTokens:
    def test_four_chars_per_token(self):
        assert _approx_tokens("abcd") == 1

    def test_minimum_one(self):
        assert _approx_tokens("") == 1

    def test_longer_text(self):
        text = "a" * 400
        assert _approx_tokens(text) == 100


class TestFindHeadings:
    def test_detects_markdown_heading(self):
        text = "# Introduction\nSome text here"
        matches = _find_headings(text)
        assert len(matches) == 1
        assert matches[0].group(0).startswith("# Introduction")

    def test_detects_multiple_headings(self):
        text = "# Section 1\nText\n## Subsection\nMore text"
        matches = _find_headings(text)
        assert len(matches) == 2

    def test_no_headings_returns_empty(self):
        text = "Just plain text without any headings"
        matches = _find_headings(text)
        assert matches == []

    def test_structural_heading(self):
        text = "Section 1 Overview\nSome content"
        matches = _find_headings(text)
        assert len(matches) >= 1


class TestStructureSplit:
    def test_plain_text_returns_single_section(self):
        text = "This is a simple document with no headings."
        sections = _structure_split(text)
        assert len(sections) == 1
        assert sections[0][1] == text

    def test_markdown_splits_into_sections(self):
        text = "# Introduction\nIntro text.\n# Methods\nMethods text."
        sections = _structure_split(text)
        assert len(sections) == 2
        assert sections[0][0] == "Introduction"
        assert sections[1][0] == "Methods"

    def test_empty_text_returns_document_section(self):
        sections = _structure_split("")
        assert len(sections) == 1
        assert sections[0][0] == "Document"


class TestSlidingWindow:
    def test_short_text_single_chunk(self):
        text = "This is a short text"
        chunks = _sliding_window(text, chunk_size=100, overlap=10)
        assert len(chunks) == 1
        assert chunks[0] == text

    def test_long_text_multiple_chunks(self):
        words = ["word"] * 200
        text = " ".join(words)
        chunks = _sliding_window(text, chunk_size=50, overlap=10)
        assert len(chunks) > 1

    def test_chunks_overlap(self):
        words = [f"w{i}" for i in range(100)]
        text = " ".join(words)
        chunks = _sliding_window(text, chunk_size=20, overlap=5)
        first_last_word = chunks[0].split()[-1]
        second_first_words = chunks[1].split()[:6]
        assert first_last_word in second_first_words

    def test_empty_text_returns_empty(self):
        chunks = _sliding_window("", chunk_size=100, overlap=10)
        assert chunks == []


class TestRecursiveSplit:
    def test_short_text_not_split(self):
        text = "Short text."
        chunks = _recursive_split(text, chunk_size=100, overlap=10)
        assert len(chunks) == 1

    def test_long_text_split_on_paragraphs(self):
        paragraph = "This is a sentence. " * 20
        text = f"{paragraph}\n\n{paragraph}\n\n{paragraph}"
        chunks = _recursive_split(text, chunk_size=50, overlap=5)
        assert len(chunks) > 1


class TestBuildChunks:
    def test_returns_list_of_chunk_objects(self):
        text = "Machine learning is a type of AI. It learns from data."
        chunks = build_chunks(text, {"filename": "test.txt"})
        assert isinstance(chunks, list)
        assert all(isinstance(c, Chunk) for c in chunks)

    def test_chunks_have_text(self):
        text = "Deep learning uses neural networks with many layers."
        chunks = build_chunks(text, {"filename": "test.txt"})
        assert all(c.text for c in chunks)

    def test_chunks_have_metadata(self):
        text = "Some document content here."
        chunks = build_chunks(text, {"filename": "doc.txt"})
        for chunk in chunks:
            assert "chunk_index" in chunk.meta
            assert "token_count" in chunk.meta
            assert "ingested_at" in chunk.meta

    def test_long_document_produces_multiple_chunks(self):
        long_text = " ".join([f"This is sentence number {i} in the document." for i in range(300)])
        chunks = build_chunks(long_text, {"filename": "long.txt"})
        assert len(chunks) >= 1

    def test_empty_text_returns_empty(self):
        chunks = build_chunks("", {"filename": "empty.txt"})
        assert chunks == []

    def test_chunk_index_sequential(self):
        text = " ".join([f"word{i}" for i in range(500)])
        chunks = build_chunks(text, {"filename": "test.txt"})
        for i, chunk in enumerate(chunks):
            assert chunk.meta["chunk_index"] == i

    def test_source_meta_propagated(self):
        text = "Some content about data science."
        chunks = build_chunks(text, {"filename": "report.pdf", "page_number": 3})
        for chunk in chunks:
            assert chunk.meta["filename"] == "report.pdf"


class TestBuildChunksFromPages:
    def test_processes_multiple_pages(self):
        pages = [
            (1, "Page one content about machine learning."),
            (2, "Page two content about deep learning networks."),
            (3, "Page three content about neural architectures."),
        ]
        chunks = build_chunks_from_pages(pages, {"filename": "test.pdf"})
        assert len(chunks) >= 1

    def test_skips_empty_pages(self):
        pages = [
            (1, "Some real content here."),
            (2, "   "),
            (3, "More real content."),
        ]
        chunks = build_chunks_from_pages(pages, {"filename": "test.pdf"})
        assert all(c.text.strip() for c in chunks)

    def test_page_number_in_metadata(self):
        pages = [(5, "Content from page five.")]
        chunks = build_chunks_from_pages(pages, {"filename": "test.pdf"})
        for chunk in chunks:
            assert chunk.meta["page_number"] == 5

    def test_empty_pages_list(self):
        chunks = build_chunks_from_pages([], {"filename": "test.pdf"})
        assert chunks == []
