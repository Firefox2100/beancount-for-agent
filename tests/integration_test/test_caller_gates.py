"""Who may do what: a person alone decides an approval, and a program owns only its own proposals.

The gate lives in `ChangeService`, not in the routers, so every transport (HTTP, MCP, the web UI) goes through it. These
tests drive the HTTP surface because it is the one where the actor is a header rather than a code path.
"""

from fastapi.testclient import TestClient

from integration_test.helpers import lunch

from beancount_mcp.api.app import create_app
from beancount_mcp.api.deps import get_caller
from beancount_mcp.config import Settings

AGENT = {"X-Actor": "agent", "X-Client-Id": "harness-a", "X-Session-Id": "s1"}
OTHER_AGENT = {"X-Actor": "agent", "X-Client-Id": "harness-b", "X-Session-Id": "s2"}
PERSON = {"X-Actor": "user"}


def propose(client, ledger="/ledgers/main"):
    version = client.get(ledger).json()["version"]
    operation = {"kind": "add_transaction", "transaction": lunch("2026-02-03")}
    response = client.post(f"{ledger}/changes", json={"operation": operation}, headers={**AGENT, "If-Match": version})
    assert response.status_code == 201, response.text
    return response


class _FakeRequest:
    """Just enough of a Request for the dependency: it reads the settings the app put on its state."""

    def __init__(self, settings):
        self.app = type("app", (), {"state": type("state", (), {"settings": settings})()})()


def test_a_request_that_names_no_actor_is_a_program():
    caller = get_caller(_FakeRequest(Settings()), None, None, None, None)
    assert caller.actor == "agent"


def test_an_actor_nobody_defined_is_refused(client):
    response = client.post("/ledgers/home/changes/x/approve", json={}, headers={"X-Actor": "sneaky"})
    assert response.status_code == 400
    assert "X-Actor must be user or agent" in response.text


def test_a_program_cannot_approve_a_proposal(client, ledger):
    change = propose(client, ledger).json()
    denied = client.post(f"{ledger}/changes/{change['id']}/approve", json={}, headers=AGENT)
    assert denied.status_code == 403
    assert "[user_only]" in denied.text or "user_only" in denied.text
    assert client.get(f"{ledger}/transactions").json()["total"] == 0

    approved = client.post(f"{ledger}/changes/{change['id']}/approve", json={}, headers=PERSON)
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"


def test_a_program_cannot_reject_either(client, ledger):
    change = propose(client, ledger).json()
    assert client.post(f"{ledger}/changes/{change['id']}/reject", json={}, headers=AGENT).status_code == 403
    assert client.post(f"{ledger}/changes/{change['id']}/reject", json={}, headers=PERSON).status_code == 200


def test_a_program_revises_only_its_own_proposal(client, ledger):
    change = propose(client, ledger).json()
    amended = {"operation": {"kind": "add_transaction", "transaction": lunch("2026-02-04")}}
    assert client.put(f"{ledger}/changes/{change['id']}", json=amended, headers=OTHER_AGENT).status_code == 403
    assert client.post(f"{ledger}/changes/{change['id']}/withdraw", json={}, headers=OTHER_AGENT).status_code == 403
    assert client.put(f"{ledger}/changes/{change['id']}", json=amended, headers=AGENT).status_code == 200


def test_the_approval_token_is_what_lets_a_request_speak_as_the_person(tmp_path):
    app = create_app(Settings(data_dir=tmp_path / "data", approval_token="opensesame", _env_file=None))
    with TestClient(app) as client:
        # Setup itself is a person's work, so it already needs the token.
        person = {**PERSON, "X-Approval-Token": "opensesame"}
        client.post("/ledgers", json={"id": "home"}, headers=person)
        for account in ("Assets:Bank", "Expenses:Food"):
            client.post("/ledgers/home/accounts", json={"account": account, "date": "2026-01-01"}, headers=person)
        change = propose(client, "/ledgers/home").json()
        bare = client.post("/ledgers/home/changes/{}/approve".format(change["id"]), json={}, headers=PERSON)
        assert bare.status_code == 403
        assert "X-Approval-Token" in bare.text
        wrong = client.post(
            "/ledgers/home/changes/{}/approve".format(change["id"]), json={},
            headers={**PERSON, "X-Approval-Token": "wrong"},
        )
        assert wrong.status_code == 403
        right = client.post(
            "/ledgers/home/changes/{}/approve".format(change["id"]), json={},
            headers={**PERSON, "X-Approval-Token": "opensesame"},
        )
        assert right.status_code == 200


def test_a_crash_between_the_ledger_and_the_record_does_not_post_twice(client, ledger):
    """The intent is recorded before the ledger is written, so a read settles a half-done approval instead of redoing it."""
    from beancount_mcp.ledger.pending import PendingStore

    change = propose(client, ledger).json()
    service = client.app.state.change_service
    ledger_object = service._store.open(ledger.rsplit("/", 1)[-1])
    with ledger_object.lock:
        pending = PendingStore(ledger_object.root)
        record = pending.get(change["id"])
        applied = ledger_object.apply(record.operation)  # the ledger now carries the entry
        record.phase = "applying"  # … and the process died before the record said so
        record.before_version = change["base_version"]
        pending.save(record)

    listed = client.get(f"{ledger}/changes", params={"status": "approved"}).json()
    assert [item["id"] for item in listed] == [change["id"]]
    assert listed[0]["result_version"] == applied.version
    assert "interrupted" in (listed[0]["resolution_note"] or "")
    assert client.get(f"{ledger}/transactions").json()["total"] == 1
    # A retry is refused as already decided, and nothing is posted a second time.
    assert client.post(f"{ledger}/changes/{change['id']}/approve", json={}, headers=PERSON).status_code == 409
    assert client.get(f"{ledger}/transactions").json()["total"] == 1
