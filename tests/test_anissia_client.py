from __future__ import annotations

import httpx
import pytest

from app.anissia_client import AnissiaAPIError, AnissiaClient


def mock_client(handler) -> AnissiaClient:
    return AnissiaClient(transport=httpx.MockTransport(handler))


@pytest.mark.asyncio
async def test_autocorrect_parses_wrapped_candidates() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.params["q"] == "약사의 혼잣말"
        return httpx.Response(
            200,
            json={"code": "ok", "data": ["123 약사의 혼잣말", "456 원피스"]},
        )

    async with mock_client(handler) as client:
        assert await client.autocorrect(" 약사의 혼잣말 ") == [
            (123, "약사의 혼잣말"),
            (456, "원피스"),
        ]


@pytest.mark.asyncio
async def test_schedule_accepts_unwrapped_payload() -> None:
    async with mock_client(
        lambda request: httpx.Response(200, json=[{"animeNo": 1}])
    ) as client:
        assert await client.get_schedule(0) == [{"animeNo": 1}]


@pytest.mark.asyncio
async def test_search_all_pages_collects_content() -> None:
    requested_pages: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        page = request.url.path.rsplit("/", 1)[-1]
        requested_pages.append(page)
        number = int(page)
        return httpx.Response(
            200,
            json={
                "code": "ok",
                "data": {
                    "content": [{"animeNo": number + 1}],
                    "totalPages": 3,
                    "last": number == 2,
                },
            },
        )

    async with mock_client(handler) as client:
        assert await client.search_all_pages("title") == [
            {"animeNo": 1},
            {"animeNo": 2},
            {"animeNo": 3},
        ]
    assert requested_pages == ["0", "1", "2"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "payload, message",
    [
        ({"code": "error", "data": []}, "returned code"),
        ({"code": "ok"}, "missing data"),
        ({"code": "ok", "data": {"content": "bad"}}, "data.content"),
    ],
)
async def test_search_list_rejects_malformed_wrappers(
    payload: object,
    message: str,
) -> None:
    async with mock_client(
        lambda request: httpx.Response(200, json=payload)
    ) as client:
        with pytest.raises(AnissiaAPIError, match=message):
            await client.search_list("title")


@pytest.mark.asyncio
async def test_http_errors_are_wrapped() -> None:
    async with mock_client(
        lambda request: httpx.Response(503, text="unavailable")
    ) as client:
        with pytest.raises(AnissiaAPIError, match="request failed"):
            await client.get_detail(1)


@pytest.mark.asyncio
async def test_injected_client_is_not_closed() -> None:
    injected = httpx.AsyncClient(
        base_url="https://example.test",
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json={"code": "ok", "data": {}})
        ),
    )
    wrapper = AnissiaClient(client=injected)
    await wrapper.get_detail(1)
    await wrapper.aclose()
    assert not injected.is_closed
    await injected.aclose()


@pytest.mark.asyncio
async def test_constructor_and_argument_validation() -> None:
    client = httpx.AsyncClient()
    transport = httpx.MockTransport(lambda request: httpx.Response(200))
    with pytest.raises(ValueError, match="mutually exclusive"):
        AnissiaClient(client=client, transport=transport)
    await client.aclose()

    async with AnissiaClient(transport=transport) as wrapper:
        with pytest.raises(ValueError, match="week"):
            await wrapper.get_schedule(9)
        with pytest.raises(ValueError, match="query"):
            await wrapper.autocorrect(" ")
