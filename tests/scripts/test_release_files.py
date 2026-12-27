"""Unit tests for scripts/release_files.py (release checksums, reproducible builds)."""

from __future__ import annotations

import hashlib
import shutil
import subprocess

import pytest

pytestmark = pytest.mark.unit


@pytest.fixture
def release_files(load_script):
    return load_script("release_files")


def _folder(path, files):
    path.mkdir()
    for name, data in files.items():
        (path / name).write_bytes(data)
    return path


def test_checksums_are_sorted_by_name_in_sha256sum_format(release_files, tmp_path):
    folder = _folder(tmp_path / "dist", {"b.whl": b"wheel", "a.tar.gz": b"sdist"})
    text = release_files.checksums(folder.iterdir())
    assert text == (
        f"{hashlib.sha256(b'sdist').hexdigest()}  a.tar.gz\n"
        f"{hashlib.sha256(b'wheel').hexdigest()}  b.whl\n"
    )


CHECKER = (
    ["sha256sum", "-c"]
    if shutil.which("sha256sum")
    else ["shasum", "-a", "256", "-c"] if shutil.which("shasum") else None
)


@pytest.mark.skipif(CHECKER is None, reason="needs sha256sum or shasum")
def test_sha256sum_accepts_the_checksums(release_files, tmp_path):
    folder = _folder(tmp_path / "dist", {"a.tar.gz": b"sdist", "b.whl": b"wheel"})
    (folder / "SHA256SUMS").write_text(
        release_files.checksums(list(folder.iterdir())), encoding="utf-8"
    )
    assert CHECKER is not None
    result = subprocess.run(
        [*CHECKER, "SHA256SUMS"], cwd=folder, capture_output=True, encoding="utf-8"
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_identical_builds_have_no_differences(release_files, tmp_path):
    files = {"a.tar.gz": b"sdist", "b.whl": b"wheel"}
    assert (
        release_files.differences(_folder(tmp_path / "1", files), _folder(tmp_path / "2", files))
        == []
    )


def test_differences_name_changed_and_missing_files(release_files, tmp_path):
    first = _folder(tmp_path / "1", {"a.tar.gz": b"sdist", "b.whl": b"wheel"})
    second = _folder(tmp_path / "2", {"a.tar.gz": b"sdist, later", "c.whl": b"other"})
    assert release_files.differences(first, second) == ["a.tar.gz", "b.whl", "c.whl"]


def test_compare_fails_with_the_differing_files(release_files, tmp_path, capsys):
    first = _folder(tmp_path / "1", {"a.tar.gz": b"sdist"})
    second = _folder(tmp_path / "2", {"a.tar.gz": b"sdist, later"})
    assert release_files.main(["compare", str(first), str(second)]) == 1
    assert "differ: a.tar.gz" in capsys.readouterr().err
    assert release_files.main(["compare", str(first), str(first)]) == 0


def test_checksums_command_writes_the_file(release_files, tmp_path):
    folder = _folder(tmp_path / "dist", {"a.tar.gz": b"sdist"})
    output = tmp_path / "SHA256SUMS"
    assert release_files.main(["checksums", str(folder / "a.tar.gz"), "-o", str(output)]) == 0
    assert (
        output.read_text(encoding="utf-8") == f"{hashlib.sha256(b'sdist').hexdigest()}  a.tar.gz\n"
    )


def test_the_sbom_gets_a_serial_number_of_its_wheel(release_files, tmp_path):
    import json
    import re

    folder = _folder(tmp_path / "dist", {"a-1.0-py3-none-any.whl": b"wheel"})
    other = _folder(tmp_path / "other", {"a-1.0-py3-none-any.whl": b"another wheel"})
    sbom = tmp_path / "a.cdx.json"
    sbom.write_text('{"bomFormat": "CycloneDX", "specVersion": "1.6"}', encoding="utf-8")
    wheel = folder / "a-1.0-py3-none-any.whl"
    assert release_files.main(["serial", str(sbom), str(wheel)]) == 0
    document = json.loads(sbom.read_text(encoding="utf-8"))
    # What SBOM attestation needs to accept it as CycloneDX (actions/attest).
    assert document["bomFormat"] and document["specVersion"] and document["serialNumber"]
    assert re.fullmatch(r"urn:uuid:[0-9a-f-]{36}", document["serialNumber"])
    assert release_files.serial_number(wheel) == document["serialNumber"]
    assert release_files.serial_number(other / "a-1.0-py3-none-any.whl") != document["serialNumber"]
