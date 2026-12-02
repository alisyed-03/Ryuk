from ryuk.core.formatting import human_bytes, human_duration, human_speed


def test_human_bytes() -> None:
    assert human_bytes(None) == "—"
    assert human_bytes(512) == "512 B"
    assert human_bytes(1536) == "1.5 KB"
    assert human_bytes(5 * 1024**3) == "5.0 GB"


def test_human_speed() -> None:
    assert human_speed(None) == "—"
    assert human_speed(2 * 1024**2) == "2.0 MB/s"


def test_human_duration() -> None:
    assert human_duration(None) == "—"
    assert human_duration(9.6) == "0:10"
    assert human_duration(75) == "1:15"
    assert human_duration(3725) == "1:02:05"
