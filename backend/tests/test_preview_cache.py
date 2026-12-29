"""Worker-local preview isolation and resource limits."""
from collections import OrderedDict
from unittest.mock import patch


def test_preview_cache_is_private_bounded_and_expires():
    from app.services.operations import documents as docs

    clock = [0]
    with patch.multiple(
        docs, _pages=OrderedDict(), _PAGE_CACHE_BYTES=8, _PAGE_CACHE_ENTRIES=2,
        monotonic=lambda: clock[0],
    ):
        first = ("alpha", "doc", b"hash", 1)
        second = ("beta", "doc", b"hash", 1)
        third = ("alpha", "doc", b"hash", 2)
        docs._remember_page(first, b"page")
        assert docs._cached_page(second) is None
        docs._remember_page(second, b"new")
        docs._remember_page(third, b"other")
        assert docs._cached_page(first) is None
        assert docs._cached_page(second) == b"new"
        docs._discard_pages("alpha", {"doc"})
        assert docs._cached_page(third) is None
        assert docs._cached_page(second) == b"new"
        docs._remember_page(first, b"too large")
        assert docs._cached_page(first) is None
        clock[0] = docs._PAGE_TTL
        assert docs._cached_page(second) is None
        assert not docs._pages
