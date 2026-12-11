"""scripts/helios_shots.py: the page list, the rules for one page, the report and the contact sheet (no browser)."""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "helios_shots.py"
spec = importlib.util.spec_from_file_location("helios_shots", SCRIPT)
assert spec and spec.loader
shots = importlib.util.module_from_spec(spec)
sys.modules["helios_shots"] = shots
spec.loader.exec_module(shots)

GOOD = {"main_found": True, "text_len": 300, "scroll_w": 412, "client_w": 412,
        "fonts": {"Roboto Flex": ["loaded"], "Material Symbols Rounded": ["loaded"]}}


def test_every_route_helios_defines_has_a_page():
    plain, prefixes = shots.app_routes(shots.APP_TSX.read_text(encoding="utf-8"))
    assert {"inbox", "security", "livemap", "more", "voice"} <= plain
    assert {"rules", "plugins", "ari"} <= prefixes
    assert shots.uncovered(shots.PAGES, plain, prefixes) == []


def test_a_new_route_without_a_page_is_found():
    src = ('const parse = (h: string) => (["map2", "inbox", "newthing"].includes(h)'
           ' || h.startsWith("rules/") ? h : "map");')
    plain, prefixes = shots.app_routes(src)
    assert plain == {"map2", "inbox", "newthing"} and prefixes == {"rules"}
    found = shots.uncovered((shots.Page("inbox", "inbox"),), plain, prefixes)
    assert "route 'newthing' has no page" in found and "routes rules/... have no page" in found


def test_a_page_for_a_route_that_is_gone_is_found():
    found = shots.uncovered((shots.Page("old", "old"),), {"inbox"}, set())
    assert any("not a route" in f for f in found)


def test_page_names_are_unique_and_phone_only_pages_are_marked():
    names = [p.name for p in shots.PAGES]
    assert len(names) == len(set(names))
    assert {p.name for p in shots.PAGES if p.sizes == ("phone",)} == {"livemap", "more"}


def test_a_good_page_has_no_problems():
    assert shots.judge(GOOD, "phone") == []
    assert shots.judge(GOOD, "desktop") == []


def test_a_blank_page_is_found():
    assert shots.judge({**GOOD, "text_len": 3}, "desktop")[0].startswith("blank")


def test_sideways_scroll_counts_on_the_phone_only_and_allows_one_pixel():
    wide = {**GOOD, "scroll_w": 480, "wide_by": "div.card"}
    assert "sideways scroll" in shots.judge(wide, "phone")[0] and "div.card" in shots.judge(wide, "phone")[0]
    assert shots.judge(wide, "desktop") == []
    assert shots.judge({**GOOD, "scroll_w": 413}, "phone") == []


def test_errors_images_and_remote_requests_are_found():
    m = {**GOOD, "console_errors": ["Failed to load resource (404)"], "page_errors": ["TypeError: x"],
         "broken_images": ["http://x/a.png"],
         "remote_requests": ["https://fonts.googleapis.com/css2?family=Roboto", "https://example.com/a.js"]}
    probs = shots.judge(m, "desktop")
    assert any(p.startswith("console error") for p in probs) and any(p.startswith("uncaught error") for p in probs)
    assert any(p.startswith("broken image") for p in probs)
    assert any(p.startswith("remote font or icon request") for p in probs)
    assert any(p.startswith("request outside this server") for p in probs)


def test_a_font_that_did_not_load_from_the_bundle_is_found():
    m = {**GOOD, "fonts": {"Roboto Flex": ["error"], "Material Symbols Rounded": ["loaded"]}}
    assert shots.judge(m, "desktop") == ["font Roboto Flex was not loaded from the bundle (error)"]
    assert any("not used" in p for p in shots.judge({**GOOD, "fonts": {}}, "desktop"))


def test_a_page_that_never_showed_its_main_area_is_found_and_not_also_called_blank():
    probs = shots.judge({"main_found": False, "fonts": GOOD["fonts"]}, "phone")
    assert probs == ["the page never showed its main area"]


def test_requests_to_the_same_server_over_http_or_ws_are_not_remote():
    base = "http://127.0.0.1:8600"
    assert not shots.remote("http://127.0.0.1:8600/helios/assets/a.js", base)
    assert not shots.remote("ws://127.0.0.1:8600/ws", base)
    assert not shots.remote("data:font/woff2;base64,AAAA", base)
    assert shots.remote("https://fonts.gstatic.com/s/x.woff2", base)


RESULTS = [
    {"page": "map", "size": "desktop", "ok": True, "problems": [], "shot": "desktop/map.png"},
    {"page": "map", "size": "phone", "ok": False, "problems": ["blank: 0 characters of text in the main area", "a | b"],
     "shot": "phone/map.png"},
]


def test_the_report_is_a_table_with_one_row_per_shot():
    md = shots.report_md(RESULTS, ["demo data skipped (jobs): boom"])
    assert "2 shots, 1 fine, 1 with problems." in md
    assert "| map | desktop | yes |  |" in md
    assert "| map | phone | no | blank: 0 characters of text in the main area; a \\| b |" in md
    assert "- demo data skipped (jobs): boom" in md


def test_the_contact_sheet_shows_every_shot_and_the_problems_under_it():
    page = shots.contact_sheet([*RESULTS, {**RESULTS[0], "problems": ["<script>x</script>"], "ok": False}])
    assert page.count("<img") == 3
    assert 'src="desktop/map.png"' in page and 'src="phone/map.png"' in page
    assert "blank: 0 characters" in page
    assert "<script>x</script>" not in page and "&lt;script&gt;" in page
    assert "gradient" not in page


def test_only_picks_one_page_or_says_which_exist():
    assert [p.name for p in shots.pick("inbox")] == ["inbox"]
    with pytest.raises(SystemExit) as e:
        shots.pick("nope")
    assert "inbox" in str(e.value)


def test_the_throwaway_config_is_valid_and_keeps_the_clock_quiet(tmp_path):
    from argus.config import load_config

    cfg_file = tmp_path / "argus.yaml"
    cfg_file.write_text(shots.demo_yaml(8765), encoding="utf-8")
    cfg = load_config(cfg_file)
    assert cfg.server.port == 8765 and cfg.server.host == "127.0.0.1"
    assert not cfg.backup.enabled and not cfg.brief.enabled and not cfg.guidance.enabled
    assert cfg.plugins.live == []


@pytest.mark.skipif(os.environ.get("ARGUS_SHOTS") != "1", reason="starts a server and a browser; set ARGUS_SHOTS=1")
def test_the_whole_run_makes_a_shot_a_report_and_a_contact_sheet(tmp_path):
    r = subprocess.run([sys.executable, str(SCRIPT), "--out", str(tmp_path), "--only", "inbox"],
                       capture_output=True, text=True, timeout=300)
    assert r.returncode in (0, 1), r.stderr
    assert (tmp_path / "desktop" / "inbox.png").stat().st_size > 1000
    assert (tmp_path / "phone" / "inbox.png").exists()
    assert "| inbox | phone |" in (tmp_path / "report.md").read_text(encoding="utf-8")
    assert "<img" in (tmp_path / "index.html").read_text(encoding="utf-8")
