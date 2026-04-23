from pathlib import Path

from vm.setup import _hashes_from_manifest


def test_hashes_from_manifest_reads_gnu_style_checksums(tmp_path: Path):
    sums_path = tmp_path / "SHA256SUMS"
    sums_path.write_text(
        "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa  image.qcow2\n"
    )

    assert _hashes_from_manifest(sums_path) == {
        "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
    }


def test_hashes_from_manifest_reads_bsd_style_checksums(tmp_path: Path):
    sums_path = tmp_path / "image.SHA256SUM"
    sums_path.write_text(
        "SHA256 (CentOS-Stream-GenericCloud-10-latest.x86_64.qcow2) = "
        "74e01dfe5d0bd1beaa6ef0fc02f88ac4f00c1169f605c4238ca4b28645fa81ef\n"
    )

    assert _hashes_from_manifest(sums_path) == {
        "74e01dfe5d0bd1beaa6ef0fc02f88ac4f00c1169f605c4238ca4b28645fa81ef"
    }
