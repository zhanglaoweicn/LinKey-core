import sqlite3
from contextlib import closing

import pytest

from deeptutor.services.session.sqlite_store import SQLiteSessionStore


def seed(conn):
    conn.execute("INSERT INTO sessions(id, created_at, updated_at) VALUES ('s',1,1)")
    conn.execute("INSERT INTO turns(id,session_id,created_at,updated_at) VALUES('t','s',1,1)")
    conn.execute("INSERT INTO turn_submissions(client_submission_id,request_digest,session_id,turn_id) VALUES('c','d','s','t')")
    conn.executemany(
        "INSERT INTO turn_events(turn_id,seq,type,timestamp,created_at) VALUES('t',?,'progress',1,1)",
        [(i,) for i in range(1, 10)],
    )
    conn.commit()


@pytest.mark.parametrize("table", ["turns", "sessions"])
def test_raw_cleanup_cannot_orphan_chat(tmp_path, table):
    path = tmp_path / "chat.db"
    SQLiteSessionStore(path)
    with closing(sqlite3.connect(path)) as conn:
        conn.execute("PRAGMA foreign_keys=OFF")
        seed(conn)
        with pytest.raises(sqlite3.IntegrityError, match="chat references"):
            with conn:
                conn.execute(f"DELETE FROM {table}")
        assert not conn.execute("PRAGMA foreign_key_check").fetchall()
        assert conn.execute("SELECT count(*) FROM turn_events").fetchone() == (9,)
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute(f"DELETE FROM {table}")
        assert not conn.execute("PRAGMA foreign_key_check").fetchall()
        assert not conn.execute("SELECT * FROM turn_events").fetchall()
        assert conn.execute("SELECT turn_id FROM turn_submissions").fetchall() == (
            [(None,)] if table == "turns" else []
        )


def test_existing_orphans_preserved_and_unrelated_deletion_allowed(tmp_path):
    path = tmp_path / "chat.db"
    SQLiteSessionStore(path)
    with closing(sqlite3.connect(path)) as conn:
        seed(conn)
        conn.execute("PRAGMA foreign_keys=OFF")
        # Reproduce the pre-guard behavior on a throwaway database.
        for name in ("turns", "sessions"):
            conn.execute(f"DROP TRIGGER IF EXISTS guard_{name}_delete")
            conn.execute(f"DELETE FROM {name}")
        conn.commit()
        before = conn.execute("PRAGMA foreign_key_check").fetchall()
        assert len(before) == 11
    for _ in range(2):
        SQLiteSessionStore(path)
    with closing(sqlite3.connect(path)) as conn:
        conn.execute("INSERT INTO sessions(id,created_at,updated_at) VALUES('other',1,1)")
        conn.execute("DELETE FROM sessions WHERE id='other'")
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == before
