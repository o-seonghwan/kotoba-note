"""노래 검색 — Apple iTunes Search API (공개 API, Key 불필요).

노래 메타데이터(제목·가수·앨범·발매일·앨범 이미지·공식 링크)만 가져온다. 가사는 제공하지 않으며 크롤링하지 않는다.
https://performance-partners.apple.com/search-api
"""
from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass

import httpx

log = logging.getLogger("kotoba.songs")
ITUNES_URL = "https://itunes.apple.com/search"


class SongSearchError(Exception):
    def __init__(self, message: str = "노래 검색 서비스에 연결하지 못했습니다. 잠시 후 다시 시도하거나 노래 정보를 직접 입력해 주세요."):
        super().__init__(message)
        self.message = message


@dataclass
class SongResult:
    external_id: str
    title: str
    artist: str
    album: str | None
    release_date: str | None
    artwork_url: str | None
    service_url: str | None

    def to_dict(self) -> dict:
        return asdict(self)


def _parse(item: dict) -> SongResult | None:
    if item.get("kind") not in (None, "song") or not item.get("trackId") or not item.get("trackName"):
        return None
    art = item.get("artworkUrl100")
    return SongResult(
        external_id=f"itunes:{item['trackId']}",
        title=str(item["trackName"])[:300],
        artist=str(item.get("artistName") or "")[:300],
        album=(item.get("collectionName") or None),
        release_date=(item.get("releaseDate") or "")[:10] or None,
        artwork_url=art.replace("100x100bb", "300x300bb") if art else None,
        service_url=item.get("trackViewUrl"),
    )


def search_songs(term: str, limit: int = 20, http_get=None) -> list[SongResult]:
    term = term.strip()
    if not term:
        return []
    get = http_get or httpx.get
    try:
        r = get(ITUNES_URL, params={"term": term[:100], "country": "JP", "media": "music", "entity": "song",
                                    "limit": limit, "lang": "ja_jp"}, timeout=8.0)
    except httpx.TimeoutException as exc:
        raise SongSearchError("노래 검색 시간이 초과되었습니다. 다시 시도하거나 노래 정보를 직접 입력해 주세요.") from exc
    except httpx.HTTPError as exc:
        log.warning("노래 검색 연결 실패: %s", type(exc).__name__)
        raise SongSearchError() from exc
    if r.status_code == 429:
        raise SongSearchError("노래 검색 요청이 너무 많습니다. 1분 뒤 다시 시도해 주세요.")
    if r.status_code != 200:
        raise SongSearchError()
    try:
        data = json.loads(r.text)
    except ValueError as exc:
        raise SongSearchError("노래 검색 결과를 해석하지 못했습니다.") from exc
    out: list[SongResult] = []
    seen: set[str] = set()
    for item in data.get("results", []):
        s = _parse(item)
        if s and s.external_id not in seen:
            seen.add(s.external_id)
            out.append(s)
    return out
