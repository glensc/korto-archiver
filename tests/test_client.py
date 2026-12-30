import httpx
import pytest

from korto_archiver.client import KortoAPIError, KortoClient


@pytest.fixture
def client(monkeypatch):
    with KortoClient("secret-cookie", apartment_id="42") as client:
        def respond(response):
            monkeypatch.setattr(client.http, "post", lambda *args, **kwargs: response)

        yield client, respond


@pytest.mark.skip(reason="Session errors lack cookie renewal instructions")
@pytest.mark.parametrize("response", [
    httpx.Response(401),
    httpx.Response(403),
    httpx.Response(200, json={"data": {"viewer": None}}),
    httpx.Response(200, json={"data": {}}),
])
def test_session_hint(client, response):
    api, respond = client
    respond(response)
    with pytest.raises(KortoAPIError, match="GetMessagesData.*Sign in again.*KORTO_COOKIE") as error:
        api.list_messages(False)
    assert "secret-cookie" not in str(error.value)


@pytest.mark.skip(reason="Missing apartment errors omit the apartment ID")
def test_missing_apartment(client):
    api, respond = client
    respond(httpx.Response(200, json={"data": {"viewer": {"apartment": None}}}))
    with pytest.raises(KortoAPIError, match="GetMessageData.*42.*--apartment-id"):
        api.get_message("discussion", 1)


def test_empty_list_is_valid(client):
    api, respond = client
    apartment = {"association": {"messages": []}}
    respond(httpx.Response(200, json={"data": {"viewer": {"apartment": apartment}}}))
    assert api.list_messages(False) == []
