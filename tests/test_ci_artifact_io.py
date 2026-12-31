"""Exercise GitHub transport and untrusted ZIPs without a network or GitHub credentials."""

import hashlib
import importlib.util
import io
from pathlib import Path
from urllib.error import HTTPError
from zipfile import ZipFile, ZipInfo

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "tools/ci/artifact_io.py"
spec = importlib.util.spec_from_file_location("artifact_io", SCRIPT)
ci = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ci)


def zip_bytes(*names):
    data = io.BytesIO()
    with ZipFile(data, "w") as archive:
        for name in names:
            archive.writestr(name, b"contents")
    return data.getvalue()


def metadata(data):
    return dict(id=123, name="edit-macos", size_in_bytes=len(data), expired=False,
                digest="sha256:" + hashlib.sha256(data).hexdigest())


@pytest.fixture
def github(monkeypatch):
    client = ci.GitHub("mock")
    monkeypatch.setattr(client._opener, "open", lambda *a, **kw: pytest.fail("Unexpected API call"))
    return client


def test_get_and_zip_consume_only_the_fixed_api_endpoint(github):
    path = "actions/runs/123/jobs?filter=all&per_page=100&page=1"
    data = zip_bytes("manifest.json", "macos plate 試験.watPart")
    calls = []

    def fetch(request, timeout):
        assert timeout and request.get_method() == "GET"
        assert request.get_header("Authorization") == "Bearer mock"
        calls.append(request.full_url)
        return io.BytesIO(b'{"jobs":[]}' if request.full_url.endswith(path) else data)

    github._opener.open = fetch
    assert github.get(path) == {"jobs": []}
    assert github.archive(metadata(data) | {"archive_download_url": "https://untrusted.invalid"}) == {
        "manifest.json": b"contents", "macos plate 試験.watPart": b"contents"}
    assert calls == [ci.API + path, ci.API + "actions/artifacts/123/zip"]


@pytest.mark.parametrize("path", ["//other", "https://other", "../evil", "a/../b?x=1", "%2e%2e/p", "a\nb"])
def test_no_untrusted_api_paths(github, path):
    with pytest.raises(ValueError, match="API path"):
        github.get(path)


def test_redirect_strips_auth_and_refuses_cleartext_or_unrelated_hosts():
    request = ci.Request(ci.API + "actions/artifacts/123/zip", headers={"Authorization": "mock"})
    redirect = ci._StorageRedirect()
    store = "artifact.blob.core.windows.net"
    signed = f"https://{store}/data?sig=private"
    redirected = redirect.redirect_request(request, None, 302, "", {}, signed)
    assert redirected.full_url == signed and not redirected.header_items()
    for url in [f"http://{store}", f"https://{store}.example", f"https://user@{store}",
                f"https://{store}:8443/", "file:///tmp/a"]:
        with pytest.raises(ValueError):
            redirect.redirect_request(request, None, 302, "", {}, url)


@pytest.mark.parametrize("failure", [OSError("private"), HTTPError("private", 404, "private", {}, None)])
def test_network_errors_hide_signed_urls_and_credentials(github, failure):
    def fail(*args, **kwargs):
        raise failure

    github._opener.open = fail
    with pytest.raises(ValueError, match="request failed") as exc:
        github.get("actions/runs/123")
    assert "private" not in str(exc.value) and exc.value.__suppress_context__


@pytest.mark.parametrize("changes", [
    {"id": True}, {"id": "../zip"}, {"expired": True}, {"digest": None}, {"digest": "sha256:ABC"},
    {"size_in_bytes": 0}, {"size_in_bytes": 16 * ci.MIB + 1},
    {"name": "EXPERIMENTAL-win", "size_in_bytes": 200 * ci.MIB + 1},
])
def test_invalid_metadata_never_downloads(github, changes):
    with pytest.raises(ValueError):
        github.archive(metadata(b"contents") | changes)


def test_archive_size_digest_and_format(github):
    data = zip_bytes("manifest.json")
    github._opener.open = lambda *a, **kw: io.BytesIO(data)
    for changes in ({"size_in_bytes": len(data) + 1}, {"size_in_bytes": len(data) - 1},
                    {"digest": "sha256:" + "0" * 64}):
        with pytest.raises(ValueError, match="size|digest"):
            github.archive(metadata(data) | changes)
    github._opener.open = lambda *a, **kw: io.BytesIO(b"invalid")
    with pytest.raises(ValueError, match="ZIP"):
        github.archive(metadata(b"invalid"))


@pytest.mark.parametrize("name", ["../history", "/history", "x/y", r"x\y", "C:history", "NUL.txt",
                                  "file ", "file.", "MANIFEST.JSON", ".hidden"])
def test_reject_unsafe_and_duplicate_zip_entries(github, name):
    data = zip_bytes("manifest.json", name)
    github._opener.open = lambda *a, **kw: io.BytesIO(data)
    with pytest.raises(ValueError, match="Unsafe"):
        github.archive(metadata(data))


def test_no_links_or_unbounded_expansion():
    link = ZipInfo("link")
    link.external_attr = 0o120777 << 16
    with pytest.raises(ValueError, match="Unsafe"):
        ci._members(zip_bytes(link), 1000)
    with pytest.raises(ValueError, match="count or size"):
        ci._members(zip_bytes("test"), 1)
    with pytest.raises(ValueError, match="count or size"):
        ci._members(zip_bytes(*map(str, range(17))), 1000)
