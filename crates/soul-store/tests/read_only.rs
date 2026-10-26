//! Synthetic sources only. The strict OS share boundary is Windows-specific.
#[cfg(windows)]
mod common;

#[cfg(not(windows))]
#[test]
fn strict_read_only_source_is_explicitly_unsupported_without_windows_share_guards() {
    let root = tempfile::tempdir().unwrap();
    let path = root.path().join("soul.db");
    let error = soul_store::SqlCipherStore::open_read_only(
        &path,
        &soul_store::TestKeyProvider::from_seed("synthetic unsupported source"),
    )
    .unwrap_err();
    assert!(error.to_string().contains("Windows"));
    assert!(!path.exists());
}

#[cfg(windows)]
mod windows {
    use super::common::{event, id};
    use rusqlite::Connection;
    use soul_schema::common::Subject;
    use soul_schema::event::EventKind;
    use soul_store::{DpapiKeyProvider, KeyProvider, SqlCipherStore, TestKeyProvider};
    use soul_store_api::{EventFilter, EventStore};
    use std::path::{Path, PathBuf};

    fn keys() -> TestKeyProvider {
        TestKeyProvider::from_seed("synthetic-read-only-source")
    }
    fn raw(path: &Path) -> Connection {
        let conn = Connection::open(path).unwrap();
        conn.execute_batch(&format!(
            "PRAGMA key = \"x'{}'\";",
            keys().database_key().unwrap().to_hex()
        ))
        .unwrap();
        conn
    }
    fn sidecar(path: &Path, suffix: &str) -> PathBuf {
        let mut value = path.as_os_str().to_os_string();
        value.push(suffix);
        value.into()
    }
    fn names(root: &Path) -> Vec<String> {
        let mut names: Vec<_> = std::fs::read_dir(root)
            .unwrap()
            .map(|e| e.unwrap().file_name().to_string_lossy().into_owned())
            .collect();
        names.sort();
        names
    }
    type Artifact = (String, Vec<u8>, u64, std::time::SystemTime);
    fn artifacts(root: &Path) -> Vec<Artifact> {
        names(root)
            .into_iter()
            .map(|name| {
                let path = root.join(&name);
                let metadata = std::fs::metadata(&path).unwrap();
                (
                    name,
                    std::fs::read(path).unwrap(),
                    metadata.len(),
                    metadata.modified().unwrap(),
                )
            })
            .collect()
    }
    fn assert_artifacts_unchanged(root: &Path, before: &[Artifact]) {
        let after = artifacts(root);
        assert_eq!(
            after.iter().map(|e| e.0.as_str()).collect::<Vec<_>>(),
            before.iter().map(|e| e.0.as_str()).collect::<Vec<_>>(),
            "source artifact names changed"
        );
        let mut changes = Vec::new();
        for (old, new) in before.iter().zip(&after) {
            let bytes_equal = old.1 == new.1;
            let length_equal = old.2 == new.2;
            let modified_equal = old.3 == new.3;
            if !bytes_equal || !length_equal || !modified_equal {
                changes.push(format!("{}: bytes_equal={bytes_equal}, length_equal={length_equal}, modified_equal={modified_equal}",old.0));
            }
        }
        assert!(
            changes.is_empty(),
            "source artifact changes: {}",
            changes.join("; ")
        );
    }
    // Copy all three files from an idle synthetic writer, never just main.
    // fs::copy closes its handles before the quiet destination is inspected.
    fn stable_source(destination: &Path, name: &str, statements: &str) -> PathBuf {
        let source = tempfile::tempdir().unwrap();
        let path = source.path().join("soul.db");
        let mut writer = SqlCipherStore::open(&path, &keys()).unwrap();
        writer
            .append_event(event(
                id("301"),
                "2026-10-25T01:00:00Z",
                EventKind::ImportItem,
                Subject::Owner,
            ))
            .unwrap();
        if !statements.is_empty() {
            let plant = raw(&path);
            plant.execute_batch(statements).unwrap();
            plant.close().unwrap();
        }
        let target = destination.join(name);
        for suffix in ["", "-wal", "-shm"] {
            std::fs::copy(sidecar(&path, suffix), sidecar(&target, suffix)).unwrap();
        }
        writer.close().unwrap();
        source.close().unwrap();
        target
    }

    #[test]
    fn read_only_refuses_writes_and_does_not_upgrade_an_older_schema_or_inject_uri_options() {
        let root = tempfile::tempdir().unwrap();
        let path = stable_source(
            root.path(),
            "source 中文 # % &.db",
            "UPDATE meta SET value='1' WHERE key='schema_version'; DROP TABLE assistance_work;",
        );
        let before = artifacts(root.path());
        let mut reader = SqlCipherStore::open_read_only(&path, &keys()).unwrap();
        assert_eq!(reader.list_events(&EventFilter::all()).unwrap().len(), 1);
        assert!(reader
            .append_event(event(
                id("302"),
                "2026-10-25T02:00:00Z",
                EventKind::ImportItem,
                Subject::Owner
            ))
            .is_err());
        reader.close().unwrap();
        assert_artifacts_unchanged(root.path(), &before);
        let inspect = raw(&path);
        assert_eq!(
            inspect
                .query_row(
                    "SELECT value FROM meta WHERE key='schema_version'",
                    [],
                    |r| r.get::<_, String>(0)
                )
                .unwrap(),
            "1"
        );
        assert_eq!(
            inspect
                .query_row(
                    "SELECT count(*) FROM sqlite_schema WHERE name='assistance_work'",
                    [],
                    |r| r.get::<_, i64>(0)
                )
                .unwrap(),
            0
        );
    }
    #[test]
    fn read_only_filename_variants_report_bounded_sqlite_diagnostics() {
        let mut failures = Vec::new();
        for name in [
            "plain.db",
            "中文.db",
            "hash #.db",
            "percent %.db",
            "amp &.db",
            "source 中文 # % &.db",
        ] {
            let root = tempfile::tempdir().unwrap();
            let path = stable_source(root.path(), name, "");
            let before = artifacts(root.path());
            match SqlCipherStore::open_read_only(&path, &keys()) {
                Ok(reader) => reader.close().unwrap(),
                Err(error) => failures.push(format!("{name}: {error}")),
            }
            assert_artifacts_unchanged(root.path(), &before);
        }
        assert!(
            failures.is_empty(),
            "filename case diagnostics: {}",
            failures.join("; ")
        );
    }
    #[test]
    fn read_only_reads_uncheckpointed_wal_without_changing_source_artifacts() {
        let root = tempfile::tempdir().unwrap();
        let path = stable_source(root.path(), "soul.db", "");
        assert!(std::fs::metadata(sidecar(&path, "-wal")).unwrap().len() > 0);
        assert!(std::fs::metadata(sidecar(&path, "-shm")).unwrap().len() > 0);
        let before = artifacts(root.path());
        let reader = SqlCipherStore::open_read_only(&path, &keys()).unwrap();
        assert_eq!(reader.get_event(id("301")).unwrap().event_id, id("301"));
        reader.close().unwrap();
        assert_artifacts_unchanged(root.path(), &before);
    }
    #[test]
    fn existing_live_writer_is_rejected_without_changing_any_source_artifact() {
        let root = tempfile::tempdir().unwrap();
        let path = root.path().join("soul.db");
        let writer = SqlCipherStore::open(&path, &keys()).unwrap();
        let before = artifacts(root.path());
        let error = SqlCipherStore::open_read_only(&path, &keys()).unwrap_err();
        assert!(
            error.to_string().contains("source protection"),
            "unexpected refusal layer: {error}"
        );
        assert_artifacts_unchanged(root.path(), &before);
        writer.close().unwrap();
    }
    #[test]
    fn missing_database_sidecars_and_missing_or_empty_existing_key_never_create_files() {
        let root = tempfile::tempdir().unwrap();
        let missing = root.path().join("missing").join("soul.db");
        assert!(SqlCipherStore::open_read_only(&missing, &keys()).is_err());
        assert!(!root.path().join("missing").exists());
        let path = root.path().join("soul.db");
        SqlCipherStore::open(&path, &keys())
            .unwrap()
            .close()
            .unwrap();
        let before = artifacts(root.path());
        assert!(SqlCipherStore::open_read_only(&path, &keys()).is_err());
        assert_artifacts_unchanged(root.path(), &before);
        let key = root.path().join("keys.dpapi");
        assert!(DpapiKeyProvider::load_existing(&key).is_err());
        assert!(!key.exists());
        std::fs::write(&key, []).unwrap();
        let before = artifacts(root.path());
        assert!(DpapiKeyProvider::load_existing(&key).is_err());
        assert_artifacts_unchanged(root.path(), &before);
    }
    #[test]
    fn read_only_verifies_the_database_key_at_the_schema_read() {
        let root = tempfile::tempdir().unwrap();
        let path = stable_source(root.path(), "soul.db", "");
        let before = artifacts(root.path());
        let error = SqlCipherStore::open_read_only(
            &path,
            &TestKeyProvider::from_seed("wrong synthetic key"),
        )
        .unwrap_err();
        assert!(
            error.to_string().contains("schema read"),
            "wrong key failed at an unexpected layer: {error}"
        );
        assert_artifacts_unchanged(root.path(), &before);
    }
    #[test]
    fn future_schema_is_refused_at_the_schema_check_without_modifying_any_source_artifact() {
        let root = tempfile::tempdir().unwrap();
        let path = stable_source(
            root.path(),
            "soul.db",
            &format!(
                "UPDATE meta SET value='{}' WHERE key='schema_version'",
                soul_store::sql::STORE_SCHEMA_VERSION + 1
            ),
        );
        let before = artifacts(root.path());
        let error = SqlCipherStore::open_read_only(&path, &keys()).unwrap_err();
        assert!(
            error.to_string().contains("schema is unsupported"),
            "future schema failed at an unexpected layer: {error}"
        );
        assert_artifacts_unchanged(root.path(), &before);
    }
    #[test]
    fn existing_dpapi_keys_are_loaded_once_and_never_recreated_by_accessors() {
        let root = tempfile::tempdir().unwrap();
        let path = root.path().join("keys.dpapi");
        let creator = DpapiKeyProvider::new(&path);
        let expected = creator.database_key().unwrap();
        let before = artifacts(root.path());
        let provider = DpapiKeyProvider::load_existing(&path).unwrap();
        assert_eq!(provider.database_key().unwrap().expose(), expected.expose());
        assert_artifacts_unchanged(root.path(), &before);
        std::fs::remove_file(&path).unwrap();
        assert_eq!(provider.database_key().unwrap().expose(), expected.expose());
        assert!(provider.key_encryption_key().is_ok());
        assert!(!path.exists());
    }
}
