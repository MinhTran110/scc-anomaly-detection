from pathlib import Path


def test_migration_files_are_ordered_and_numbered():
    files = sorted(Path("migrations").glob("[0-9][0-9][0-9]_*.sql"))
    versions = [path.name.split("_", 1)[0] for path in files]
    assert versions == sorted(versions)
    assert len(versions) == len(set(versions))


def test_migration_runner_has_checksum_guard():
    source = Path("scripts/migrate.py").read_text()
    assert "sha256" in source
    assert "Migration checksum changed" in source
    assert "--baseline-existing" in source
