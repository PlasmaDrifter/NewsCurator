import io
import os
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

APP_ROOT = Path(__file__).resolve().parent.parent
if str(APP_ROOT) not in sys.path:
    sys.path.insert(0, str(APP_ROOT))

# Ensure initial import never touches the live runtime database
_BOOTSTRAP_DIR = tempfile.mkdtemp(prefix="newscurator_test_bootstrap_")
os.environ.setdefault("NEWSCURATOR_DATA_DIR", _BOOTSTRAP_DIR)

from app import main


@pytest.fixture()
def client_and_db(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    upload_dir = data_dir / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)
    db_path = data_dir / "news.db"

    monkeypatch.setattr(main, "DATA_DIR", data_dir)
    monkeypatch.setattr(main, "UPLOAD_DIR", upload_dir)
    monkeypatch.setattr(main, "DB_PATH", db_path)
    monkeypatch.setattr(main, "log_buffer", main.InMemoryLogBuffer(maxlen=1000))

    main.init_db()
    client = TestClient(main.app, base_url="http://testserver")
    return client, db_path, upload_dir


def _insert_feed(db_path: Path, name="Test Feed", url="https://example.com/rss", category="Computing"):
    with closing(sqlite3.connect(db_path)) as conn, conn:
        cur = conn.execute(
            "INSERT INTO feeds (name, url, category) VALUES (?, ?, ?)",
            (name, url, category),
        )
        return cur.lastrowid


def _insert_article(
    db_path: Path,
    feed_id: int,
    guid: str,
    title="Title",
    link="https://example.com/a",
    summary="Summary",
    status="unread",
    is_bookmarked=0,
    read_at=None,
    fetched_at="2026-12-19T12:00:00+00:00",
):
    with closing(sqlite3.connect(db_path)) as conn, conn:
        cur = conn.execute(
            """INSERT INTO articles
               (feed_id, guid, title, link, summary, fetched_at, status, is_bookmarked, read_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (feed_id, guid, title, link, summary, fetched_at, status, is_bookmarked, read_at),
        )
        return cur.lastrowid


def test_svg_sanitizer_blocks_unsafe_styles_and_entities():
    quoted_http = b"""<svg xmlns="http://www.w3.org/2000/svg"><path style="fill:url('http://evil.example/x')" d="M0 0"/></svg>"""
    cleaned_http = main._sanitize_svg(quoted_http)
    assert b"http://evil.example" not in cleaned_http

    data_uri = b"""<svg xmlns="http://www.w3.org/2000/svg"><path style="fill:url('data:image/svg+xml;base64,AAAA')" d="M0 0"/></svg>"""
    cleaned_data = main._sanitize_svg(data_uri)
    assert b"data:" not in cleaned_data

    valid_svg = b"""<svg xmlns="http://www.w3.org/2000/svg"><defs><linearGradient id="g"/></defs><path style="fill:url(#g)" d="M0 0"/></svg>"""
    cleaned_valid = main._sanitize_svg(valid_svg)
    assert b"url(#g)" in cleaned_valid

    entity_svg = b"""<!DOCTYPE svg [<!ENTITY xxe "boom">]><svg xmlns="http://www.w3.org/2000/svg"><title>&xxe;</title></svg>"""
    with pytest.raises(ValueError, match="Entity declarations"):
        main._sanitize_svg(entity_svg)


def test_ssrf_validator_blocks_internal_and_non_http_urls():
    assert not main._validate_public_http_url("http://127.0.0.1:5006/")
    assert not main._validate_public_http_url("http://localhost/feed")
    assert not main._validate_public_http_url("http://169.254.169.254/latest/meta-data/")
    assert not main._validate_public_http_url("http://192.168.1.1/rss")
    assert not main._validate_public_http_url("http://[::1]:5006/")
    assert not main._validate_public_http_url("file:///etc/passwd")
    assert not main._validate_public_http_url("javascript:alert(1)")

    with patch("socket.getaddrinfo", return_value=[(2, 1, 6, "", ("93.184.216.34", 443))]):
        assert main._validate_public_http_url("https://example.com/feed.xml")


def test_safe_http_url_and_clean_summary():
    assert main._safe_http_url("javascript:alert(1)") == ""
    assert main._safe_http_url("data:text/html,<script>alert(1)</script>") == ""
    assert main._safe_http_url("https://example.com/post") == "https://example.com/post"

    cleaned = main.clean_summary({"summary": "<script>alert(1)</script><style>.x{color:red}</style><p>Hello &amp; world</p>"})
    assert "alert(1)" not in cleaned
    assert "color:red" not in cleaned
    assert cleaned == "Hello & world"


def test_favicon_allowlist_and_open_redirect_defense(client_and_db):
    client, db_path, _ = client_and_db
    resp = client.post("/settings/update-favicon", data={"favicon": "https://evil.example/x"}, follow_redirects=False)
    assert resp.status_code == 303

    with closing(sqlite3.connect(db_path)) as conn:
        val = conn.execute("SELECT value FROM settings WHERE key = 'favicon'").fetchone()[0]
    assert val == "/static/favicons/newspaper.svg"

    # Even if corrupted directly in DB, /favicon.ico must refuse external redirect
    with closing(sqlite3.connect(db_path)) as conn, conn:
        conn.execute("UPDATE settings SET value = 'https://evil.example/' WHERE key = 'favicon'")
    ico_resp = client.get("/favicon.ico", follow_redirects=False)
    assert ico_resp.status_code == 302
    assert ico_resp.headers["location"] == "/static/favicons/newspaper.svg"


def test_upload_favicon_size_cap_and_svg_sanitization(client_and_db):
    client, db_path, upload_dir = client_and_db
    oversized = b"\x89PNG\r\n\x1a\n" + (b"0" * (main._MAX_FAVICON_BYTES + 10))
    resp = client.post(
        "/settings/upload-favicon",
        files={"file": ("big.png", io.BytesIO(oversized), "image/png")},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    assert list(upload_dir.iterdir()) == []

    bad_svg = b"""<!DOCTYPE svg [<!ENTITY a "b">]><svg xmlns="http://www.w3.org/2000/svg"><title>&a;</title></svg>"""
    resp2 = client.post(
        "/settings/upload-favicon",
        files={"file": ("bad.svg", io.BytesIO(bad_svg), "image/svg+xml")},
        follow_redirects=False,
    )
    assert resp2.status_code == 303
    assert list(upload_dir.iterdir()) == []

    good_svg = b"""<svg xmlns="http://www.w3.org/2000/svg"><circle cx="12" cy="12" r="10"/></svg>"""
    resp3 = client.post(
        "/settings/upload-favicon",
        files={"file": ("ok.svg", io.BytesIO(good_svg), "image/svg+xml")},
        follow_redirects=False,
    )
    assert resp3.status_code == 303
    assert len(list(upload_dir.iterdir())) == 1
    with closing(sqlite3.connect(db_path)) as conn:
        assert conn.execute("SELECT COUNT(*) FROM custom_favicons").fetchone()[0] == 1


def test_color_validation_and_dynamic_css_escaping(client_and_db):
    client, _db_path, _ = client_and_db
    client.post(
        "/categories/add",
        data={"name": "Injected", "color": "red;background:url(https://evil.example)"},
        follow_redirects=False,
    )
    client.post(
        "/settings/update-theme",
        data={"theme_name": "custom", "theme_bg": '#a"b;c}', "theme_accent": "#0f0"},
        follow_redirects=False,
    )
    css_resp = client.get("/dynamic.css")
    assert css_resp.status_code == 200
    assert "evil.example" not in css_resp.text
    assert '#a"b;c}' not in css_resp.text
    assert "#888888" in css_resp.text
    assert "#00ff00" in css_resp.text.lower()


def test_api_limit_clamping(client_and_db):
    client, db_path, _ = client_and_db
    feed_id = _insert_feed(db_path, url="https://example.com/limit")
    for i in range(5):
        _insert_article(db_path, feed_id, guid=f"g-{i}", title=f"Article {i}")

    resp_neg = client.get("/api/articles?limit=-2")
    assert resp_neg.status_code == 200
    assert len(resp_neg.json()["articles"]) == 1

    resp_zero = client.get("/api/articles?limit=0")
    assert resp_zero.status_code == 200
    assert len(resp_zero.json()["articles"]) == 1

    # Verify history read_at flows through /api/articles correctly (sqlite3.Row column access)
    _insert_article(db_path, feed_id, guid="h-1", title="Read Item", status="read", read_at="2026-12-19T11:00:00+00:00")
    hist_resp = client.get("/api/articles?history=1")
    assert hist_resp.status_code == 200
    hist_items = hist_resp.json()["articles"]
    assert len(hist_items) == 1
    assert hist_items[0]["read_at"] == "2026-12-19T11:00:00+00:00"
    assert hist_items[0]["read_at_ago"] != ""

    for i in range(10):
        main.log_buffer.append(f"line-{i}")
    logs_resp = client.get("/api/logs?limit=0")
    assert logs_resp.status_code == 200
    assert len(logs_resp.json()["logs"]) == 1


def test_status_interval_and_reorder_validation(client_and_db):
    client, db_path, _ = client_and_db
    feed_id = _insert_feed(db_path, url="https://example.com/status")
    art_id = _insert_article(db_path, feed_id, guid="s-1")

    bad_status = client.post(f"/article/{art_id}/status", json={"status": "archived"})
    assert bad_status.status_code == 400

    ok_status = client.post(f"/article/{art_id}/status", json={"status": "read"})
    assert ok_status.status_code == 200
    assert ok_status.json()["status"] == "read"

    missing_json = client.post("/article/999999/status", json={"status": "read"})
    assert missing_json.status_code == 404
    assert missing_json.json() == {"success": False}

    missing_form = client.post("/article/999999/status", data={"status": "unread"})
    assert missing_form.status_code == 404
    assert missing_form.json() == {"success": False}

    client.post("/settings/update-interval", data={"refresh_interval": "999999999"}, follow_redirects=False)
    with closing(sqlite3.connect(db_path)) as conn:
        assert conn.execute("SELECT value FROM settings WHERE key = 'refresh_interval'").fetchone()[0] == "1440"

    assert client.post("/categories/reorder", content="{bad", headers={"Content-Type": "application/json"}).status_code == 400
    assert client.post("/categories/reorder", json=["not-a-dict"]).status_code == 400
    assert client.post("/categories/reorder", json={"order": [123]}).status_code == 400
    assert client.post("/categories/reorder", json={"order": ["Space", "Linux"]}).status_code == 200


def test_mark_all_read_case_insensitive_and_bookmarked_scope(client_and_db):
    client, db_path, _ = client_and_db
    feed_id = _insert_feed(db_path, url="https://example.com/cat", category="Linux")
    _insert_article(db_path, feed_id, guid="b-1", title="Bookmarked 100%", is_bookmarked=1)
    unbookmarked_id = _insert_article(db_path, feed_id, guid="b-2", title="Normal 1000", is_bookmarked=0)

    # Search for literal '%' must not match '1000'
    search_resp = client.get("/api/articles?q=100%25&category=linux")
    titles = [a["title"] for a in search_resp.json()["articles"]]
    assert titles == ["Bookmarked 100%"]

    # Mark all read scoped to bookmarks only marks the bookmarked article
    resp = client.post(
        "/articles/mark-all-read",
        data={"category": "linux", "source": "all", "q": "", "bookmarked": "1"},
    )
    assert resp.status_code == 200
    assert resp.json()["count"] == 1

    with closing(sqlite3.connect(db_path)) as conn:
        st = conn.execute("SELECT status FROM articles WHERE id = ?", (unbookmarked_id,)).fetchone()[0]
    assert st == "unread"


def test_csrf_and_security_headers(client_and_db):
    client, _, _ = client_and_db
    get_resp = client.get("/api/status")
    assert get_resp.status_code == 200
    assert get_resp.headers["x-content-type-options"] == "nosniff"
    assert get_resp.headers["x-frame-options"] == "DENY"

    cross_origin = client.post("/api/logs/clear", headers={"Origin": "https://evil.example"})
    assert cross_origin.status_code == 403

    cross_site = client.post("/api/logs/clear", headers={"Sec-Fetch-Site": "cross-site"})
    assert cross_site.status_code == 403

    same_origin = client.post("/api/logs/clear", headers={"Origin": "http://testserver"})
    assert same_origin.status_code == 200


def test_edit_feed_duplicate_url_and_fetch_outside_tx(client_and_db):
    client, db_path, _ = client_and_db
    f1 = _insert_feed(db_path, name="F1", url="https://example.com/1")
    _insert_feed(db_path, name="F2", url="https://example.com/2")

    with patch.object(main, "_validate_public_http_url", return_value=True):
        # Duplicate URL should redirect cleanly rather than 500
        dup_resp = client.post(
            f"/feeds/{f1}/edit",
            data={"name": "F1", "url": "https://example.com/2", "category": "Computing"},
            follow_redirects=False,
        )
        assert dup_resp.status_code == 303

        # Verify DB is writable while _download_and_parse_feed executes
        def fake_download(feed_dict, use_cache=True):
            with closing(sqlite3.connect(db_path, timeout=0.5)) as conn, conn:
                conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('tx_probe', 'ok')")
            return {
                "feed_id": feed_dict["id"],
                "feed_name": feed_dict["name"],
                "not_modified": False,
                "error_only": False,
                "err_msg": None,
                "etag": "e1",
                "last_modified": "lm1",
                "entries": [("shared-guid", "T", "https://example.com/post", "S", "")],
                "total_entries": 1,
            }

        with patch.object(main, "_download_and_parse_feed", side_effect=fake_download):
            add_resp = client.post(
                "/feeds/add",
                data={"name": "F3", "url": "https://example.com/3", "category": "Computing"},
                follow_redirects=False,
            )
            assert add_resp.status_code == 303

    with closing(sqlite3.connect(db_path)) as conn:
        assert conn.execute("SELECT value FROM settings WHERE key = 'tx_probe'").fetchone()[0] == "ok"


def test_per_feed_guid_uniqueness_and_legacy_migration(tmp_path, monkeypatch):
    data_dir = tmp_path / "legacy"
    data_dir.mkdir()
    db_path = data_dir / "news.db"

    with closing(sqlite3.connect(db_path)) as conn, conn:
        conn.execute("CREATE TABLE feeds (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, url TEXT NOT NULL UNIQUE, category TEXT NOT NULL DEFAULT 'Computing', enabled INTEGER NOT NULL DEFAULT 1)")
        conn.execute("CREATE TABLE articles (id INTEGER PRIMARY KEY AUTOINCREMENT, feed_id INTEGER NOT NULL, guid TEXT NOT NULL UNIQUE, title TEXT NOT NULL, link TEXT NOT NULL, summary TEXT, image_url TEXT, published TEXT, fetched_at TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'unread', FOREIGN KEY(feed_id) REFERENCES feeds(id))")
        f1 = conn.execute("INSERT INTO feeds (name, url) VALUES ('A', 'https://example.com/a')").lastrowid
        f2 = conn.execute("INSERT INTO feeds (name, url) VALUES ('B', 'https://example.com/b')").lastrowid
        conn.execute("INSERT INTO articles (feed_id, guid, title, link, fetched_at) VALUES (?, 'same-guid', 'T1', 'https://example.com/1', '2026-12-19T00:00:00+00:00')", (f1,))

    monkeypatch.setattr(main, "DATA_DIR", data_dir)
    monkeypatch.setattr(main, "UPLOAD_DIR", data_dir / "uploads")
    monkeypatch.setattr(main, "DB_PATH", db_path)
    main.init_db()

    with closing(sqlite3.connect(db_path)) as conn, conn:
        conn.execute("INSERT INTO articles (feed_id, guid, title, link, fetched_at) VALUES (?, 'same-guid', 'T2', 'https://example.com/2', '2026-12-19T00:00:00+00:00')", (f2,))
        cnt = conn.execute("SELECT COUNT(*) FROM articles WHERE guid = 'same-guid'").fetchone()[0]
    assert cnt == 2


def test_apply_self_update_refuses_dirty_git_tree(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    app_dir = repo / "app"
    app_dir.mkdir(parents=True)
    subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=repo, check=True)
    tracked = app_dir / "file.py"
    tracked.write_text("x = 1\n")
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=repo, check=True, capture_output=True)
    tracked.write_text("x = 2\n")

    monkeypatch.setattr(main, "BUNDLE_DIR", app_dir)
    with pytest.raises(RuntimeError, match="uncommitted changes"):
        main.apply_self_update("v9.9.9")


def test_save_feed_result_does_not_cache_etag_on_parse_error(client_and_db):
    _, db_path, _ = client_and_db
    feed_id = _insert_feed(db_path, url="https://example.com/broken")
    with closing(sqlite3.connect(db_path)) as conn, conn:
        conn.row_factory = sqlite3.Row
        main._save_feed_result(
            conn,
            {
                "feed_id": feed_id,
                "feed_name": "Broken",
                "not_modified": False,
                "error_only": False,
                "err_msg": "Parse error",
                "etag": "bad-etag",
                "last_modified": "bad-lm",
                "entries": [],
                "total_entries": 0,
            },
        )
        row = conn.execute("SELECT etag, last_modified, last_error FROM feeds WHERE id = ?", (feed_id,)).fetchone()
    assert row["etag"] is None
    assert row["last_modified"] is None
    assert row["last_error"] == "Parse error"


def test_render_pages_escape_javascript_links(client_and_db):
    client, db_path, _ = client_and_db
    feed_id = _insert_feed(db_path, url="https://example.com/xss")
    _insert_article(db_path, feed_id, guid="x-1", title="Bad Link", link="javascript:alert(1)")

    html = client.get("/").text
    assert "javascript:alert(1)" not in html
    assert client.get("/feeds").status_code == 200
