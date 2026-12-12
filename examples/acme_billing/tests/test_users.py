from app.users import accounts
from app.web import Client


def test_invite_respects_seat_limit():
    owner = {"role": "owner", "org": "tiny"}
    for i in range(5):
        assert Client(owner).call("POST", "/users/invite", email=f"u{i}@x.io")[0] == 200
    assert Client(owner).call("POST", "/users/invite", email="u6@x.io")[0] == 402


def test_invalid_email():
    owner = {"role": "owner", "org": "other"}
    assert Client(owner).call("POST", "/users/invite", email="nope")[0] == 400
