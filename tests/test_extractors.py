import asyncio

from app.extractors import GenericExtractor, NaverExtractor, TistoryExtractor, get_extractor


class Response:
    def __init__(self, text: str, url: str) -> None:
        self.text = text
        self.url = url

    def raise_for_status(self) -> None:
        return None


class Client:
    def __init__(self, response: Response) -> None:
        self.response = response
        self.calls = []

    async def get(self, url: str, **kwargs):
        self.calls.append((url, kwargs))
        return self.response


def test_generic_extracts_only_safe_allowed_links_and_deduplicates() -> None:
    client = Client(
        Response(
            """
            <a href="/files/a.srt">a</a>
            <a href="/files/a.srt#again">duplicate</a>
            <a href="javascript:alert(1)">bad</a>
            <a href="https://user:pass@example.com/b.smi">credentials</a>
            <a href="/files/readme.txt">text</a>
            """,
            "https://example.com/post/1",
        )
    )

    candidates = asyncio.run(
        GenericExtractor(client=client).extract("https://example.com/start")
    )

    assert [(item.url, item.filename) for item in candidates] == [
        ("https://example.com/files/a.srt", "a.srt")
    ]
    assert client.calls[0][1]["follow_redirects"] is True


def test_tistory_uses_attachment_filename_and_redirect_base() -> None:
    client = Client(
        Response(
            '<a href="../attachment/download?id=1" data-file-name="episode 01.smi">x</a>',
            "https://blog.tistory.com/posts/10",
        )
    )
    extractor = TistoryExtractor(client=client)

    candidates = asyncio.run(extractor.extract("https://blog.tistory.com/10"))

    assert extractor.can_handle("https://blog.tistory.com/10")
    assert candidates[0].url == "https://blog.tistory.com/attachment/download?id=1"
    assert candidates[0].filename == "episode 01.smi"
    assert isinstance(get_extractor("https://blog.tistory.com/10"), TistoryExtractor)


def test_tistory_converts_google_drive_view_link_to_direct_download() -> None:
    client = Client(
        Response(
            """
            <a href="https://drive.google.com/file/d/1WYWipsCiLeu2YAQMe3J21-WcCsmucFm-/view?usp=drive_link">
                download
            </a>
            """,
            "https://felia.tistory.com/1177",
        )
    )

    candidates = asyncio.run(
        TistoryExtractor(client=client).extract("https://felia.tistory.com/1177")
    )

    assert [(item.url, item.filename) for item in candidates] == [
        (
            "https://drive.google.com/uc?export=download&id=1WYWipsCiLeu2YAQMe3J21-WcCsmucFm-",
            "download",
        )
    ]


def test_tistory_converts_google_drive_open_link_but_rejects_lookalike_host() -> None:
    client = Client(
        Response(
            """
            <a href="https://drive.google.com/open?id=abc_123-XYZ">valid</a>
            <a href="https://drive.google.com.evil.example/open?id=bad">invalid</a>
            """,
            "https://blog.tistory.com/10",
        )
    )

    candidates = asyncio.run(
        TistoryExtractor(client=client).extract("https://blog.tistory.com/10")
    )

    assert [(item.url, item.filename) for item in candidates] == [
        ("https://drive.google.com/uc?export=download&id=abc_123-XYZ", "valid")
    ]


def test_generic_converts_google_drive_and_preserves_episode_hint() -> None:
    client = Client(
        Response(
            """
            <a href="https://drive.google.com/file/d/abc_123-XYZ/view">11화</a>
            <a href="https://drive.google.com/uc?authuser=0&id=direct_456&export=download">
              episode 12
            </a>
            """,
            "https://example.blogspot.com/post",
        )
    )

    candidates = asyncio.run(
        GenericExtractor(client=client).extract(
            "https://example.blogspot.com/post"
        )
    )

    assert [(item.url, item.filename) for item in candidates] == [
        ("https://drive.google.com/uc?export=download&id=abc_123-XYZ", "11화"),
        ("https://drive.google.com/uc?export=download&id=direct_456", "episode 12"),
    ]


def test_tistory_uses_anchor_text_for_extensionless_legacy_cdn() -> None:
    client = Client(
        Response(
            '<a href="https://t1.daumcdn.net/cfile/tistory/ABC123">episode_11.zip</a>',
            "https://legacy.tistory.com/1",
        )
    )

    candidates = asyncio.run(
        TistoryExtractor(client=client).extract("https://legacy.tistory.com/1")
    )

    assert [(item.url, item.filename) for item in candidates] == [
        ("https://t1.daumcdn.net/cfile/tistory/ABC123", "episode_11.zip")
    ]


class MultiResponseClient:
    def __init__(self, responses: dict[str, Response]) -> None:
        self.responses = responses

    async def get(self, url: str, **kwargs):
        return self.responses[url]


def test_naver_follows_main_frame_and_extracts_attachment() -> None:
    page = "https://blog.naver.com/user/123"
    frame = "https://blog.naver.com/PostView.naver?blogId=user&logNo=123"
    attachment = "https://download.blog.naver.com/open/token/episode%2011.ass"
    client = MultiResponseClient(
        {
            page: Response(
                '<iframe id="mainFrame" src="/PostView.naver?blogId=user&amp;logNo=123"></iframe>',
                page,
            ),
            frame: Response(f'<a href="{attachment}">파일 다운로드</a>', frame),
        }
    )

    candidates = asyncio.run(NaverExtractor(client=client).extract(page))

    assert [(item.url, item.filename) for item in candidates] == [
        (attachment, "episode 11.ass")
    ]
    assert isinstance(get_extractor(page), NaverExtractor)
