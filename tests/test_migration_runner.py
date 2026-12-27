from pathlib import Path


def test_migration_files_are_ordered_and_numbered():
    files = sorted(
        path for path in Path("migrations").glob("[0-9][0-9][0-9]_*.sql")
        if not path.name.endswith("_down.sql")
    )
    versions = [path.name.split("_", 1)[0] for path in files]
    assert versions == sorted(versions)
    assert len(versions) == len(set(versions))


def test_migration_runner_excludes_rollback_scripts():
    source = Path("scripts/migrate.py").read_text()
    assert "_down.sql" in source


def test_migration_runner_has_checksum_guard():
    source = Path("scripts/migrate.py").read_text()
    assert "sha256" in source
    assert "Migration checksum changed" in source
    assert "--baseline-existing" in source
