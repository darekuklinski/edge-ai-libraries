import asyncio

import pytest
from langchain_core.documents import Document

from app import decision_model


def test_context_selection_uses_validated_document_indices(monkeypatch):
    documents = [Document(page_content=f"Document {index}") for index in range(6)]
    calls = {}

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {"choices": [{"message": {"content": '{"keep":[2,4]}'}}]}

    class Client:
        def __init__(self, **kwargs):
            calls["client_options"] = kwargs

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            pass

        async def post(self, url, json):
            calls["url"] = url
            calls["payload"] = json
            return Response()

    monkeypatch.setattr(decision_model.httpx, "AsyncClient", Client)
    selected = asyncio.run(
        decision_model.select_context_documents(
            "question", documents, "decision-model", "http://ovms:8080/v3/"
        )
    )

    assert selected == [documents[1], documents[3]]
    assert calls["url"] == "http://ovms:8080/v3/chat/completions"
    assert calls["payload"]["chat_template_kwargs"] == {"enable_thinking": False}
    assert calls["payload"]["messages"][1]["content"].find('"question": "question"') >= 0


@pytest.mark.parametrize(
    "content",
    [
        "not json",
        '{"keep":[999]}',
        '{"keep":[1,1]}',
        '{"keep":[true]}',
        '{"keep":[]}',
    ],
)
def test_context_selection_rejects_invalid_or_untrusted_output(monkeypatch, content):
    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {"choices": [{"message": {"content": content}}]}

    class Client:
        def __init__(self, **_kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            pass

        async def post(self, *_args, **_kwargs):
            return Response()

    monkeypatch.setattr(decision_model.httpx, "AsyncClient", Client)
    documents = [Document(page_content=f"Document {index}") for index in range(6)]
    with pytest.raises(decision_model.ContextSelectionError, match="invalid context selection"):
        asyncio.run(
            decision_model.select_context_documents(
                "question", documents, "decision-model", "http://ovms:8080/v3"
            )
        )


def test_context_selection_skips_model_when_under_document_limit(monkeypatch):
    monkeypatch.setattr(
        decision_model.httpx,
        "AsyncClient",
        lambda **_kwargs: pytest.fail("No decision request is needed within the cap"),
    )
    documents = [Document(page_content="one"), Document(page_content="two")]
    assert asyncio.run(
        decision_model.select_context_documents(
            "question", documents, "decision-model", "http://ovms:8080/v3"
        )
    ) == documents
