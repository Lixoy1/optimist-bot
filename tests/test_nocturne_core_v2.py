        self.assertIn("knowledge_candidates_v2",tables)
        self.assertEqual(self.conn.execute("PRAGMA foreign_keys").fetchone()[0],2)

    def test_schema_migration_is_idempotent(self):
        first = apply_core_schema(self.conn)
        second = apply_core_schema(self.conn)
        self.assertTrue(first.applied)
        self.assertFalse(second.applied)
        self.assertEqual(first.schema_sha256,second.schema_sha256)
        self.assertEqual(
            self.conn.execute("SELECT COUNT(*) FROM nocturne_core_schema_migrations").fetchone()[0],2
        )

    def test_local_catalogue_import_is_archive_only_and_idempotent(self):
        apply_core_schema(self.conn)