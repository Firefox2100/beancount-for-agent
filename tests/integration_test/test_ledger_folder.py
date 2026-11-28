"""A ledger folder is reached the same way on any machine: absolute, and without needing a symlink privilege."""

import io
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from beancount_mcp.api.app import create_app
from beancount_mcp.config import Settings

Image = pytest.importorskip("PIL.Image")


def picture() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (60, 40), "white").save(buffer, "PNG")
    return buffer.getvalue()


def open_accounts(client: TestClient) -> None:
    client.post("/ledgers", json={"id": "main", "operating_currencies": ["USD"]})
    for account in ("Assets:Bank", "Expenses:Food"):
        assert client.post("/ledgers/main/accounts", json={"account": account, "date": "2026-01-01"}).status_code == 201


def booked(client: TestClient) -> str:
    made = client.post(
        "/ledgers/main/transactions",
        json={"date": "2026-03-02", "narration": "Lunch", "postings": [
            {"account": "Expenses:Food", "units": {"number": "12.50", "currency": "USD"}},
            {"account": "Assets:Bank", "units": {"number": "-12.50", "currency": "USD"}}]},
    )
    assert made.status_code == 201, made.text
    return made.json()["transaction"]["id"]


def test_a_relative_data_dir_still_finds_the_documents_folder(tmp_path, monkeypatch):
    # The shipped default is `data_dir = Path("data")`. A ledger root that stays relative cannot be compared with the
    # absolute paths Beancount reports, so every stored receipt would look missing.
    monkeypatch.chdir(tmp_path)
    client = TestClient(create_app(Settings(data_dir=Path("data"))))
    open_accounts(client)
    ident = booked(client)
    stored = client.post("/ledgers/main/receipts", files={"file": ("lunch.png", picture(), "image/png")}, data={"transaction": ident})
    assert stored.status_code == 201, stored.text
    receipt = stored.json()
    assert receipt["linked"] is True
    assert client.get("/ledgers/main/receipts").json()[0]["transactions"] == [ident]
    assert (Path("data") / "main" / receipt["path"]).is_file()


def test_a_write_still_works_when_a_directory_symlink_is_refused(tmp_path, monkeypatch):
    # Windows without Developer Mode (and FAT volumes or some shares) refuses a directory symlink with WinError 1314;
    # the stage copies the documents folder instead, so booking a transaction with receipts on file keeps working.
    client = TestClient(create_app(Settings(data_dir=tmp_path / "data")))
    open_accounts(client)
    ident = booked(client)
    assert client.post("/ledgers/main/receipts", files={"file": ("lunch.png", picture(), "image/png")}, data={"transaction": ident}).status_code == 201

    def refuse(self, target, target_is_directory=False):
        raise OSError(1314, "A required privilege is not held by the client")

    monkeypatch.setattr(Path, "symlink_to", refuse)
    assert booked(client)
