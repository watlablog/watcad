"""Bounded, read-only GitHub API and artifact transport for the WATCAD workflow."""

import hashlib
from http.client import HTTPException
import io
import json
from pathlib import Path, PureWindowsPath
import re
import ssl
import stat
import sys
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import build_opener, HTTPRedirectHandler, HTTPSHandler, Request
from zipfile import BadZipFile, ZipFile, ZIP_DEFLATED, ZIP_STORED
import zlib

API = "https://api.github.com/repos/watlablog/watcad/"
MIB = 1024 * 1024


class _StorageRedirect(HTTPRedirectHandler):
    """GitHub issues a short-lived signed URL. Send no API headers to storage."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        url = urlsplit(newurl)
        if (not req.full_url.endswith("/zip") or url.scheme != "https"
                or url.username is not None or url.port not in (None, 443)
                or not (url.hostname or "").endswith((".githubusercontent.com", ".blob.core.windows.net",
                                                       ".github.com"))):
            raise ValueError("Unexpected GitHub artifact redirect")
        return Request(newurl, unverifiable=True)


def _members(data, limit):
    # Never extract an archive into the checkout. Consumers allowlist the exact
    # files for their stage before moving any verified data to the input folder.
    files = {}
    seen = set()
    with ZipFile(io.BytesIO(data)) as archive:
        entries = archive.infolist()
        if not 1 <= len(entries) <= 16 or sum(entry.file_size for entry in entries) > limit:
            raise ValueError("Unexpected artifact member count or size")
        for entry in entries:
            name = entry.orig_filename
            if (not re.fullmatch(r"[\w-][\w. -]{0,199}", name) or name.endswith((".", " "))
                    or PureWindowsPath(name).is_reserved() or name.casefold() in seen
                    or stat.S_IFMT(entry.external_attr >> 16) not in (0, stat.S_IFREG)
                    or entry.flag_bits & 1 or entry.compress_type not in (ZIP_STORED, ZIP_DEFLATED)):
                raise ValueError("Unsafe or duplicate artifact entry")
            seen.add(name.casefold())
            # Bound the inflater too, even for a misleading uncompressed-size field.
            with archive.open(entry) as stream:
                files[name] = stream.read(entry.file_size + 1)
            if len(files[name]) != entry.file_size:
                raise ValueError("Truncated artifact entry")
    return files


def tls_context():
    context = ssl.create_default_context()
    # Some python.org macOS installations have no default OpenSSL bundle.
    if sys.platform == "darwin" and not context.cert_store_stats()["x509_ca"]:
        context.load_verify_locations(cafile=Path("/etc/ssl/cert.pem"))
    return context


class GitHub:
    def __init__(self, token):
        if not token or not token.isascii() or not token.isprintable():
            raise ValueError("Missing or invalid GitHub token")
        self._token = token
        self._opener = build_opener(HTTPSHandler(context=tls_context()), _StorageRedirect())

    def _read(self, path, limit):
        if (not re.fullmatch(r"[a-zA-Z0-9_.-]+(?:/[a-zA-Z0-9_.-]+)*(?:\?[a-zA-Z0-9_=&.-]+)?", path)
                or any(part in (".", "..") for part in path.partition("?")[0].split("/"))):
            raise ValueError("Invalid GitHub API path")
        request = Request(API + path, headers={"Accept": "application/vnd.github+json",
                                               "X-GitHub-Api-Version": "2026-03-10"})
        request.add_unredirected_header("Authorization", "Bearer " + self._token)
        try:
            with self._opener.open(request, timeout=60) as response:
                data = response.read(limit + 1)
        except HTTPError as exc:
            raise ValueError(f"GitHub artifact request failed (HTTP {exc.code})") from None
        except (HTTPException, OSError, ValueError):
            # Never log a signed URL, credential, arbitrary response body or exception text.
            raise ValueError("GitHub artifact request failed") from None
        if len(data) > limit:
            raise ValueError("Oversized GitHub response")
        return data

    def get(self, path):
        return json.loads(self._read(path, 8 * MIB))

    def archive(self, artifact):
        artifact_id, size = artifact.get("id"), artifact.get("size_in_bytes")
        name, digest = artifact.get("name"), artifact.get("digest")
        if (type(artifact_id) is not int or artifact_id <= 0 or not isinstance(name, str)
                or artifact.get("expired") is not False or not isinstance(digest, str)
                or not re.fullmatch(r"sha256:[0-9a-f]{64}", digest)):
            raise ValueError("Expired or invalid GitHub artifact metadata")
        limit = (200 if name.startswith(("EXPERIMENTAL", "release-create-")) else 16) * MIB
        if type(size) is not int or not 0 < size <= limit:
            raise ValueError("Invalid GitHub artifact size")
        data = self._read(f"actions/artifacts/{artifact_id}/zip", size)
        if len(data) != size or "sha256:" + hashlib.sha256(data).hexdigest() != digest:
            raise ValueError("Artifact size or SHA-256 digest mismatch")
        try:
            return _members(data, limit)
        except (BadZipFile, EOFError, NotImplementedError, RuntimeError, zlib.error):
            raise ValueError("Damaged or unsupported artifact ZIP") from None
