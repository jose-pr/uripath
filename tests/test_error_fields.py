"""The `OSError`s the `data:`, `http:` and `dav:` paths raise on their own: the
`pathlib` type, with `errno`, `strerror` and a `filename` that is the path as it
prints, so that a password in a URL shows nowhere."""

import errno
import http.server

import pytest

from pathapi import http as core_http
from uripath import URIPath

PASSWORD = "hunter2"


def _check(error, error_class, number, path):
    assert type(error) is error_class
    assert error.errno == number
    assert error.strerror
    assert error.filename == str(path)
    shown = f"{error} {error!r} {error.args} {error.filename}"
    assert PASSWORD not in shown


@pytest.fixture
def site(serve_http):
    """`(at, routes)`: `at(scheme, name, **session)` is `name` on a loopback
    server, with a password in its URL; `routes[(method, name)]` is the
    `(status, headers, body)` the server answers with (else a 404). A
    `Content-Length` of its own in the headers is sent as it is."""
    routes = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format, *args):
            pass

        def _serve(self):
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            status, headers, body = routes.get(
                (self.command, self.path), (404, {}, b"")
            )
            self.send_response(status)
            if headers.get("Content-Length") != "":
                headers = {"Content-Length": str(len(body)), **headers}
                for key, value in headers.items():
                    self.send_header(key, value)
            else:
                # No length at all: the body ends with the connection.
                self.close_connection = True
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)
                if int(headers.get("Content-Length") or 0) > len(body):
                    self.close_connection = True

        do_GET = do_HEAD = do_PUT = do_DELETE = do_PROPFIND = _serve

    with serve_http(Handler) as base:
        host = base.partition("://")[2]

        def at(scheme, name, **session):
            path = URIPath(f"{scheme}://user:{PASSWORD}@{host}{name}")
            return path.with_transport(core_http.get_transport("builtin")(), **session)

        yield at, routes


@pytest.mark.parametrize(
    "operation",
    [lambda path: path.stat(), lambda path: path.read_bytes()],
    ids=["stat", "read"],
)
def test_a_data_uri_with_no_comma(operation):
    path = URIPath("data:text/plain")
    with pytest.raises(FileNotFoundError) as info:
        operation(path)
    _check(info.value, FileNotFoundError, errno.ENOENT, path)


def test_listing_a_data_uri():
    path = URIPath("data:,content")
    with pytest.raises(NotADirectoryError) as info:
        list(path.iterdir())
    _check(info.value, NotADirectoryError, errno.ENOTDIR, path)


def test_http_unlink_of_a_missing_file(site):
    at, _routes = site
    path = at("http", "/missing")
    with pytest.raises(FileNotFoundError) as info:
        path.unlink()
    _check(info.value, FileNotFoundError, errno.ENOENT, path)


def test_http_rmdir_of_a_file(site):
    at, routes = site
    routes["HEAD", "/file"] = (200, {}, b"content")
    path = at("http", "/file")
    with pytest.raises(NotADirectoryError) as info:
        path.rmdir()
    _check(info.value, NotADirectoryError, errno.ENOTDIR, path)


def test_http_index_over_the_cap(site, monkeypatch):
    at, routes = site
    monkeypatch.setattr(core_http, "MAX_REPLY_BYTES", 10)
    routes["GET", "/d/"] = (200, {"Content-Type": "text/html"}, b"x" * 100)
    path = at("http", "/d/")
    with pytest.raises(OSError) as info:
        list(path.iterdir())
    _check(info.value, OSError, errno.EFBIG, path)


def test_http_body_cut_short(site):
    at, routes = site
    routes["GET", "/file"] = (200, {"Content-Length": "100"}, b"part")
    path = at("http", "/file")
    with pytest.raises(OSError) as info:
        path.read_bytes()
    _check(info.value, OSError, errno.EIO, path)


def test_http_patch_append_with_no_size(site):
    at, routes = site
    routes["HEAD", "/log"] = (200, {"Content-Length": ""}, b"")
    path = at("http", "/log", append_mode="patch")
    with pytest.raises(OSError) as info:
        path.open("ab")
    _check(info.value, OSError, errno.EIO, path)
    assert "Content-Length" in info.value.strerror


_EMPTY = b'<?xml version="1.0"?><D:multistatus xmlns:D="DAV:"/>'


def _multistatus(href, status="200 OK"):
    return (
        '<?xml version="1.0"?><D:multistatus xmlns:D="DAV:"><D:response>'
        f"<D:href>{href}</D:href><D:status>HTTP/1.1 {status}</D:status>"
        "</D:response></D:multistatus>"
    ).encode()


def test_dav_stat_of_an_empty_multistatus(site):
    at, routes = site
    routes["PROPFIND", "/gone"] = (207, {}, _EMPTY)
    path = at("dav", "/gone")
    with pytest.raises(FileNotFoundError) as info:
        path.stat()
    _check(info.value, FileNotFoundError, errno.ENOENT, path)


def test_dav_reply_that_is_no_multistatus(site):
    at, routes = site
    routes["PROPFIND", "/page"] = (200, {"Content-Type": "text/html"}, b"<html/>")
    path = at("dav", "/page")
    with pytest.raises(OSError) as info:
        path.stat()
    _check(info.value, OSError, errno.EIO, path)


def test_dav_listing_that_names_something_else(site):
    at, routes = site
    routes["PROPFIND", "/d/"] = (207, {}, _multistatus("/elsewhere/x"))
    path = at("dav", "/d/")
    with pytest.raises(OSError) as info:
        list(path.iterdir())
    _check(info.value, OSError, errno.EIO, path)


@pytest.mark.parametrize(
    "status, error_class, number",
    [
        ("403 Forbidden", PermissionError, errno.EACCES),
        ("500 Internal Server Error", OSError, errno.EIO),
    ],
    ids=["forbidden", "failed"],
)
def test_dav_delete_that_fails_in_part(site, status, error_class, number):
    at, routes = site
    routes["DELETE", "/d"] = (207, {}, _multistatus("/d/held", status))
    path = at("dav", "/d")
    with pytest.raises(error_class) as info:
        path.rm(recursive=True)
    _check(info.value, error_class, number, path)
    assert "/d/held" in info.value.strerror
