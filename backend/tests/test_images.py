"""Uji fitur gambar resep: indeks, penamaan berkas, penyajian lewat API, dan fallback bila gambar tidak ada."""
import os, re, tempfile, json
os.environ["RECIPEMATE_DB"] = tempfile.mktemp(suffix=".db")
import pytest
from tests.helpers import OfflineOwnerClient
from app.main import app
from app.config import IMAGES_DIR, IMAGE_INDEX_PATH
from app.images import ImageStore

INDEX = json.loads(IMAGE_INDEX_PATH.read_text(encoding="utf-8"))
NAME_RE = re.compile(r"^(\d+)_[a-z0-9\-]+_[a-z0-9\-]+\.(jpg|jpeg|png)$")


@pytest.fixture(scope="module")
def client():
    with OfflineOwnerClient(app) as c:
        yield c


def test_index_covers_most_recipes_and_files_exist():
    assert len(INDEX) >= 900
    for k, v in INDEX.items():
        assert (IMAGES_DIR / v["file"]).is_file(), f"berkas hilang untuk resep {k}"


def test_filename_format_and_id_matches_key():
    for k, v in INDEX.items():
        m = NAME_RE.match(v["file"])
        assert m, v["file"]
        assert m.group(1) == k, f"id pada nama berkas harus sama dengan kunci indeks: {v['file']} vs {k}"


def test_no_orphan_or_duplicate_files():
    on_disk = {p.name for p in IMAGES_DIR.iterdir() if p.is_file()}
    indexed = [v["file"] for v in INDEX.values()]
    assert len(indexed) == len(set(indexed))
    assert on_disk == set(indexed)


def test_all_images_currently_unverified_and_have_credit():
    for k, v in INDEX.items():
        assert v["verified"] is False
        assert v["credit"].strip(), f"kredit kosong untuk resep {k}"


def test_image_store_info_for_unknown_recipe_is_empty():
    st = ImageStore()
    info = st.info(999999)  # ID tidak dikenal tidak boleh memiliki gambar
    assert info["image_url"] is None and info["image_verified"] is False
    assert not st.has(999999)


def test_card_and_detail_expose_image(client):
    d = client.get("/api/recipes/692").json()
    assert d["image_url"] == f"/api/images/{INDEX['692']['file']}"
    assert d["image_credit"] and d["image_source_url"].startswith("http")
    assert d["image_verified"] is False
    lst = client.get("/api/recipes", params={"q": "tres leches", "size": 5}).json()["items"]
    assert any(i["id"] == 684 and i["image_url"] for i in lst)


def test_existing_recipe_with_image_still_works(client):
    d = client.get("/api/recipes/32").json()
    assert d["image_url"] == f"/api/images/{INDEX['32']['file']}"
    assert d["name"] and d["steps"]


def test_image_is_served_with_cache_header(client):
    r = client.get(f"/api/images/{INDEX['692']['file']}")
    assert r.status_code == 200 and r.headers["content-type"].startswith("image/")
    assert "max-age" in r.headers.get("cache-control", "")
    assert len(r.content) > 1000


def test_unknown_and_traversal_paths_are_rejected(client):
    assert client.get("/api/images/tidak-ada.jpg").status_code == 404
    assert client.get("/api/images/..%2Fimage_index.json").status_code in (400, 404)


def test_chat_picks_carry_image_fields(client):
    a = client.post("/api/chat", json={"message": "resep rendang"}).json()
    assert a["picks"]
    for p in a["picks"]:
        assert "image_url" in p and "image_verified" in p


def test_health_reports_image_count(client):
    h = client.get("/api/health").json()
    assert h["n_images"] == len(INDEX)
