import io
import zipfile

import pytest

from app.core.config import get_settings
from app.services.ingest import storage

CSV = b"Txn ID,Posting Dt,Acct,Amt\n1,2025-01-02,6100,10.00\n"


@pytest.fixture(autouse=True)
def data_dir(monkeypatch, tmp_path):
    monkeypatch.setattr(get_settings(), "data_dir", tmp_path)
    return tmp_path


def upload(client, headers, name="gl.csv", content=CSV, **fields):
    return client.post(
        "/api/datasets/upload", headers=headers, files={"file": (name, content)}, data=fields
    )


def test_upload_creates_a_dataset_and_adds_more_files(client, auth_header, data_dir):
    headers = auth_header("reviewer")
    first = upload(client, headers)
    assert first.status_code == 201, first.text
    dataset_id = first.json()["id"]
    more = upload(client, headers, "v.csv", kind="vendors", dataset_id=str(dataset_id))
    assert more.json()["files"] == ["gl_lines/gl.csv", "vendors/v.csv"]
    # same kind again replaces the file
    again = upload(client, headers, "gl2.csv", dataset_id=str(dataset_id))
    assert again.json()["files"] == ["gl_lines/gl2.csv", "vendors/v.csv"]
    assert not (data_dir / "uploads" / str(dataset_id) / "gl_lines" / "gl.csv").exists()


def test_upload_needs_an_editor(client, auth_header, data_dir):
    assert upload(client, {}).status_code == 401
    assert upload(client, auth_header("viewer")).status_code == 403
    assert not list(data_dir.rglob("*"))


def fake_zip() -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("hello.txt", "not a workbook")
    return buffer.getvalue()


@pytest.mark.parametrize(
    ("name", "content", "status"),
    [
        ("virus.exe", CSV, 415),
        ("renamed.csv", b"MZ\x90\x00\x03\x00", 415),
        ("renamed.xlsx", CSV, 415),
        ("zipped.xlsx", fake_zip(), 415),
        ("empty.csv", b"", 400),
    ],
)
def test_bad_files_are_refused(client, auth_header, data_dir, name, content, status):
    headers = auth_header()
    resp = upload(client, headers, name, content)
    assert resp.status_code == status, resp.text
    assert not [p for p in data_dir.rglob("*") if p.is_file()]


def test_oversized_file_is_refused(client, auth_header, monkeypatch):
    monkeypatch.setattr(get_settings(), "max_upload_mb", 1)
    headers = auth_header()
    # past the Content-Length allowance, and just under it (caught while copying)
    for size in (3 * storage.CHUNK, storage.CHUNK + 10):
        assert upload(client, headers, content=b"a" * size).status_code == 413


def test_file_names_cannot_escape_their_folder():
    assert storage.safe_name("../../etc/pass wd.CSV") == "pass_wd.csv"
    assert storage.safe_name("C:\\temp\\.hidden.xlsx") == "hidden.xlsx"
    with pytest.raises(storage.UploadError):
        storage.safe_name(".csv")


def test_bad_form_values(client, auth_header):
    headers = auth_header()
    assert upload(client, headers, kind="passwords").status_code == 422
    assert upload(client, headers, dataset_id="abc").status_code == 422
    assert upload(client, headers, dataset_id="999").status_code == 404
