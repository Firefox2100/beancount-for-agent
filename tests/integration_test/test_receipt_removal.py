JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 40 + b"sainsburys"
AGENT = {"X-Actor": "agent", "X-Client-Id": "mcp"}


def test_an_unlinked_receipt_can_be_removed_by_a_person_and_goes_to_the_trash(client, wide_ledger):
    path = client.post("/ledgers/wide/receipts", files={"file": ("r.jpg", JPEG)}).json()["path"]
    assert client.delete("/ledgers/wide/receipts", params={"path": path}, headers=AGENT).status_code == 403
    done = client.delete("/ledgers/wide/receipts", params={"path": path})
    assert done.status_code == 200 and done.json()["trashed_to"].startswith(".sidecar/trash/")
    assert client.get("/ledgers/wide/receipts").json() == []
    assert client.delete("/ledgers/wide/receipts", params={"path": path}).status_code == 422


def test_a_linked_receipt_is_not_removed(client, wide_ledger):
    body = {"from_account": "Checking", "expense_account": "Food", "amount": "5 USD", "date": "2026-11-28", "ledger": "wide"}
    made = client.post("/agent/expenses", headers=AGENT, json=body).json()
    assert client.post(f"/ledgers/wide/changes/{made['id']}/approve", json={}).status_code == 200
    transaction = client.get("/ledgers/wide/transactions").json()["items"][0]["id"]
    path = client.post("/ledgers/wide/receipts", files={"file": ("r.jpg", JPEG)}).json()["path"]
    assert client.post("/ledgers/wide/receipts/attach", params={"transaction": transaction, "path": path}).status_code == 200
    refused = client.delete("/ledgers/wide/receipts", params={"path": path})
    assert refused.status_code == 422 and "linked" in refused.json()["detail"]
