"""The ledger is parsed once per unchanged set of files, not once per question.

`financial_position` asks for balances at twelve dates; without the snapshot that was thirteen parses of the same
files. The cache is keyed by each file's name, modification time and size, so an edit on disk is picked up on the next
read while repeated reads inside one request cost nothing.
"""

from beancount_mcp.ledger import engine


def _root(client, ledger):
    return client.app.state.change_service._store.open(ledger.rsplit("/", 1)[-1]).root


def _counting(monkeypatch):
    calls = []
    original = engine.loader.load_file

    def count(path, *args, **kwargs):
        calls.append(str(path))
        return original(path, *args, **kwargs)

    monkeypatch.setattr(engine.loader, "load_file", count)
    return calls


def test_many_reads_of_one_ledger_parse_it_once(client, ledger, monkeypatch):
    engine.SNAPSHOTS.drop(_root(client, ledger))
    calls = _counting(monkeypatch)
    for _ in range(3):
        assert client.get(f"{ledger}/accounts").status_code == 200
        assert client.get(f"{ledger}/balances").status_code == 200
        assert client.get(f"{ledger}/due").status_code == 200
    assert len(calls) == 1, calls


def test_an_edit_on_disk_is_read_on_the_next_read(client, ledger, monkeypatch):
    engine.SNAPSHOTS.drop(_root(client, ledger))
    assert client.get(f"{ledger}/accounts").status_code == 200
    calls = _counting(monkeypatch)
    posted = client.post(f"{ledger}/transactions", json={
        "date": "2026-02-03",
        "narration": "Lunch",
        "postings": [
            {"account": "Assets:Bank", "units": {"number": "-12.50", "currency": "USD"}},
            {"account": "Expenses:Food"},
        ],
    })
    assert posted.status_code == 201, posted.text
    balances = client.get(f"{ledger}/balances").json()
    assert any(balance["account"] == "Expenses:Food" for balance in balances)
    assert len(calls) >= 1, calls
