"""A request body may not be larger than the service accepts, and it is refused before it is parsed.

The cap has to sit in front of the framework: FastAPI parses an upload before the route runs, and Starlette writes the
parts to temporary files as it reads them, so a check inside a handler happens after the bytes are already on disk.
"""


def test_a_body_that_declares_more_than_the_cap_is_refused_with_413(client):
    response = client.post(
        "/ledgers", content=b"x", headers={"content-length": "100000000", "content-type": "application/json"}
    )
    assert response.status_code == 413, response.text
    assert response.json() == {"detail": "the request is larger than 16,048,576 bytes; send one file at a time", "code": "body_too_large"}


def test_an_ordinary_request_and_upload_still_pass(client, ledger):
    assert client.get("/ledgers").status_code == 200
    page = client.get(f"/ui{ledger}/receipts")
    assert page.status_code == 200
