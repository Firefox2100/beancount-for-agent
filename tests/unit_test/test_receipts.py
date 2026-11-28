"""Receipt names are compared the way the file systems compare them: across case and across Unicode forms."""

import unicodedata

from beancount_mcp.ledger import receipts

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 16


def test_a_decomposed_name_matches_the_composed_one_it_was_written_with(tmp_path):
    folder = tmp_path / "documents" / "receipts" / "2026"
    folder.mkdir(parents=True)
    stored = folder / unicodedata.normalize("NFD", "café.jpg")
    stored.write_bytes(JPEG)
    composed = unicodedata.normalize("NFC", "café.jpg")

    receipt = receipts.describe(tmp_path, stored, set(), {composed: ["t1"]})

    assert receipt.linked is True
    assert receipt.transactions == ["t1"]


def test_a_linked_document_path_matches_across_unicode_forms(tmp_path):
    folder = tmp_path / "documents" / "receipts" / "2026"
    folder.mkdir(parents=True)
    stored = folder / unicodedata.normalize("NFD", "café.jpg")
    stored.write_bytes(JPEG)
    linked = unicodedata.normalize("NFC", "documents/receipts/2026/café.jpg")

    assert receipts.describe(tmp_path, stored, {linked}).linked is True


def test_a_different_name_is_still_not_linked(tmp_path):
    folder = tmp_path / "documents" / "receipts" / "2026"
    folder.mkdir(parents=True)
    stored = folder / "lunch.jpg"
    stored.write_bytes(JPEG)

    assert receipts.describe(tmp_path, stored, set(), {"dinner.jpg": ["t1"]}).linked is False
