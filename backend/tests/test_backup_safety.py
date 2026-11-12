import importlib.util
import json
from pathlib import Path

import pytest


spec = importlib.util.spec_from_file_location("database_backup", Path(__file__).resolve().parents[2] / "scripts/database_backup.py")
backup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(backup)


def test_checksum_and_mode_fail_before_any_restore_command(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    archive = tmp_path / "synthetic.dump"
    archive.write_bytes(b"test archive")
    manifest = {"format_version": 1, "data_mode": "demo", "server_major": 16, "revision": "0004_reports_and_demo", "sha256": backup.sha256(archive)}
    manifest_path = archive.with_suffix(".dump.json")
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    monkeypatch.setattr(backup, "sql", lambda *args: pytest.fail("No database command is permitted before validation"))
    with pytest.raises(ValueError, match="mode"):
        backup.restore("unused", archive, "new_target", "standard")
    archive.write_bytes(b"corrupted archive")
    with pytest.raises(ValueError, match="checksum"):
        backup.restore("unused", archive, "new_target", "demo")
    with pytest.raises(ValueError, match="lowercase"):
        backup.restore("unused", archive, "invalid; DROP DATABASE postgres", "demo")


def test_backup_never_overwrites_an_existing_file(tmp_path: Path) -> None:
    archive = tmp_path / "existing.dump"
    archive.write_bytes(b"preserve")
    with pytest.raises(FileExistsError):
        backup.backup("unused", archive)
    assert archive.read_bytes() == b"preserve"
