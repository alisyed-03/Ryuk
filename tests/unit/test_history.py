from __future__ import annotations

import threading
from pathlib import Path

import pytest

from ryuk.core.history import HistoryStore
from ryuk.core.models import DownloadStatus


@pytest.fixture
def store(tmp_path: Path) -> HistoryStore:
    s = HistoryStore(tmp_path / "history.db")
    yield s
    s.close()


def _add(store: HistoryStore, title: str, **kw) -> int:
    defaults = dict(
        url=f"https://example.com/{title}",
        kind="video",
        format="mp4",
        status=DownloadStatus.COMPLETED,
    )
    defaults.update(kw)
    return store.add(title=title, **defaults)


def test_add_and_list_newest_first(store: HistoryStore) -> None:
    _add(store, "first", finished_at=1)
    _add(store, "second", finished_at=2)
    assert [e.title for e in store.list()] == ["second", "first"]


def test_roundtrip_fields(store: HistoryStore, tmp_path: Path) -> None:
    f = tmp_path / "a.mp4"
    f.write_bytes(b"x")
    entry_id = _add(store, "t", files=(f, tmp_path / "gone.gif"), site="YouTube", error=None)
    e = store.get(entry_id)
    assert e.site == "YouTube" and e.status is DownloadStatus.COMPLETED
    assert e.files == (f, tmp_path / "gone.gif")
    assert e.existing_files == (f,)


def test_search_matches_title_url_site(store: HistoryStore) -> None:
    _add(store, "Cats compilation", site="YouTube")
    _add(store, "Dogs", url="https://vimeo.com/dogs", site="Vimeo")
    assert [e.title for e in store.list("cat")] == ["Cats compilation"]
    assert [e.title for e in store.list("vimeo")] == ["Dogs"]
    assert len(store.list("")) == 2


def test_search_wildcards_are_literal(store: HistoryStore) -> None:
    _add(store, "100% real")
    _add(store, "other_thing")
    _add(store, "plain")
    assert [e.title for e in store.list("%")] == ["100% real"]
    assert [e.title for e in store.list("_")] == ["other_thing"]


def test_search_is_injection_safe(store: HistoryStore) -> None:
    _add(store, "safe")
    assert store.list("'; DROP TABLE downloads; --") == []
    assert store.count() == 1


def test_delete_and_clear(store: HistoryStore) -> None:
    a = _add(store, "a")
    _add(store, "b")
    assert store.delete(a)
    assert not store.delete(a)
    assert store.clear() == 1
    assert store.count() == 0


def test_persists_across_instances(tmp_path: Path) -> None:
    path = tmp_path / "h.db"
    s1 = HistoryStore(path)
    _add(s1, "kept")
    s1.close()
    s2 = HistoryStore(path)
    assert [e.title for e in s2.list()] == ["kept"]
    s2.close()


def test_concurrent_writes(store: HistoryStore) -> None:
    threads = [threading.Thread(target=lambda i=i: _add(store, f"t{i}")) for i in range(20)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert store.count() == 20


def test_closed_flag(tmp_path) -> None:
    store = HistoryStore(tmp_path / "h.db")
    assert not store.closed
    store.close()
    assert store.closed
