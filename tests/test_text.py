"""Layer 1: pure functions (no database, no AI)."""

import pytest

from app import config, knowledge, weather, youtube

# ---------- chunking ----------

def test_short_text_is_one_chunk_with_whitespace_collapsed():
    assert knowledge._split("  心臟病\n\n  預防  ") == ["心臟病 預防"]


def test_long_text_is_split_into_500_char_chunks_overlapping_by_100():
    text = "".join(chr(0x4E00 + i % 500) for i in range(1200))
    parts = knowledge._split(text)
    assert [len(p) for p in parts] == [500, 500, 400]
    assert parts[0][-100:] == parts[1][:100]  # overlap keeps sentences that cross a boundary
    assert parts[1][-100:] == parts[2][:100]


def test_text_of_exactly_chunk_size_is_not_split():
    assert knowledge._split("a" * knowledge.CHUNK_SIZE) == ["a" * 500]


def test_clean_drops_lone_surrogates_and_nul():
    assert knowledge._clean("ok\x00\ud83dend") == "okend"


@pytest.mark.parametrize("data", ["勞基法".encode("utf-8"), "勞基法".encode("cp950"), "\ufeff勞基法".encode("utf-8")])
def test_decode_text_handles_common_taiwan_encodings(data):
    assert knowledge._decode_text(data) == "勞基法"


def test_split_transcript_groups_lines_and_repeats_last_line():
    lines = [(float(i), "字" * 200) for i in range(5)]
    passages = knowledge._split_transcript(lines)
    assert passages[0][0] == 0.0
    assert passages[1][0] == 2.0  # the passage starts with the line that ended the previous one
    assert all(len(text) <= 700 for _, text in passages)


def test_split_transcript_of_one_short_line():
    assert knowledge._split_transcript([(3.0, "你好")]) == [(3.0, "你好")]


# ---------- query terms ----------

def test_query_terms_drop_fillers_and_make_cjk_bigrams():
    assert knowledge._query_terms("請問心臟病的症狀是什麼？") == ["心臟", "臟病", "症狀"]


def test_query_terms_keep_english_words_but_not_stopwords():
    assert knowledge._query_terms("What is the boss of Maple Story?") == ["boss", "maple", "story"]


def test_query_terms_single_cjk_character_and_dedup():
    assert knowledge._query_terms("貓 貓") == ["貓"]


def test_query_terms_of_only_fillers_is_empty():
    assert knowledge._query_terms("請問是什麼？") == []


# ---------- semantic score mapping ----------

@pytest.mark.parametrize("cosine, expected", [(0.1, 0.0), (0.2, 0.0), (0.4, 0.5), (0.6, 1.0), (0.9, 1.0)])
def test_semantic_score_maps_0_2_to_0_6_onto_0_to_1(cosine, expected):
    assert knowledge._semantic_score(cosine) == pytest.approx(expected)


# ---------- config ----------

def test_parse_accounts_from_app_accounts(monkeypatch):
    monkeypatch.setenv("APP_ACCOUNTS", "a1|amy|pw|with|bars; bad-entry ;a2|bob|pw2")
    assert config._parse_accounts() == [
        {"id": "a1", "username": "amy", "password": "pw|with|bars"},
        {"id": "a2", "username": "bob", "password": "pw2"},
    ]


def test_parse_accounts_falls_back_to_single_account(monkeypatch):
    monkeypatch.setenv("APP_ACCOUNTS", "")
    monkeypatch.setenv("APP_USERNAME", "solo")
    monkeypatch.setenv("APP_PASSWORD", "secret")
    assert config._parse_accounts() == [{"id": "acct1", "username": "solo", "password": "secret"}]


def test_float_setting_falls_back_on_bad_value(monkeypatch):
    monkeypatch.setenv("SOME_NUMBER", "not-a-number")
    assert config._float("SOME_NUMBER", 0.4) == 0.4
    monkeypatch.setenv("SOME_NUMBER", "0.7")
    assert config._float("SOME_NUMBER", 0.4) == 0.7


# ---------- YouTube links ----------

@pytest.mark.parametrize("url", [
    "dQw4w9WgXcQ",
    "https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=10s",
    "youtube.com/watch?v=dQw4w9WgXcQ",
    "https://youtu.be/dQw4w9WgXcQ",
    "https://m.youtube.com/shorts/dQw4w9WgXcQ",
    "https://www.youtube.com/embed/dQw4w9WgXcQ",
    "https://music.youtube.com/watch?v=dQw4w9WgXcQ",
])
def test_parse_video_id_accepts_common_link_shapes(url):
    assert youtube.parse_video_id(url) == "dQw4w9WgXcQ"


@pytest.mark.parametrize("url", ["", "https://example.com/watch?v=dQw4w9WgXcQ", "https://youtu.be/short",
                                 "https://www.youtube.com/channel/abc", "http://[bad"])
def test_parse_video_id_rejects_other_links(url):
    with pytest.raises(youtube.VideoError):
        youtube.parse_video_id(url)


def test_watch_url_with_and_without_start():
    assert youtube.watch_url("abc") == "https://www.youtube.com/watch?v=abc"
    assert youtube.watch_url("abc", 61.9) == "https://www.youtube.com/watch?v=abc&t=61s"


# ---------- weather county names ----------

@pytest.mark.parametrize("name, official", [("台北", "臺北市"), ("臺北市", "臺北市"), ("花蓮", "花蓮縣"), ("新竹縣", "新竹縣")])
def test_resolve_county(name, official):
    assert weather.resolve_county(name) == official


def test_resolve_county_unknown():
    assert weather.resolve_county("東京") is None
