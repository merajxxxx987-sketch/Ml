from __future__ import annotations

import os
import unittest
from unittest.mock import patch

import github_proposals


class _FakeConnection:
    def __init__(self):
        self.calls = []
        self.closed = False

    def execute(self, sql, parameters=()):
        self.calls.append((sql, parameters))
        return self

    def commit(self):
        self.calls.append(("COMMIT", ()))

    def rollback(self):
        self.calls.append(("ROLLBACK", ()))

    def close(self):
        self.closed = True


class GithubProposalPostgresRoutingTests(unittest.TestCase):
    def test_database_selects_postgres_when_managed_url_is_set(self):
        fake = object()
        with patch.dict(os.environ, {"UAA_DATABASE_URL": "postgresql://example"}, clear=True):
            with patch.object(github_proposals, "_postgres_database", return_value=fake) as factory:
                self.assertIs(github_proposals._database(), fake)
                factory.assert_called_once_with()

    def test_postgres_adapter_translates_placeholders_and_transaction_start(self):
        fake = _FakeConnection()
        adapter = github_proposals._PostgresProposalConnection(fake)
        adapter.execute("BEGIN IMMEDIATE")
        adapter.execute("SELECT * FROM proposal WHERE proposal_id=?", ("id-1",))
        adapter.commit()
        adapter.close()
        self.assertEqual(fake.calls[0], ("BEGIN", ()))
        self.assertEqual(fake.calls[1], ("SELECT * FROM proposal WHERE proposal_id=%s", ("id-1",)))
        self.assertEqual(fake.calls[2], ("COMMIT", ()))
        self.assertTrue(fake.closed)


if __name__ == "__main__":
    unittest.main()
