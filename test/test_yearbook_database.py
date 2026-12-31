"""年度回顾共用库：旧库初始化、跨连接写锁与失败回滚。"""
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Barrier

import pytest

from core import config
from core.database_manager import DbManager
from core.db.yearbook import transaction


WALL = """INSERT INTO yearbook_wall
          (year, user_id, entry, version, signature, text, created_at, updated_at)
          VALUES (?, ?, ?, 'v1', '读者', '明年见', 1, 1)"""
PROGRESS = """INSERT INTO yearbook_progress
              (year, user_id, revision, game, mode, question_keys, answers, step)
              VALUES (?, ?, 'edition', ?, '{}', '["q1"]', '[]', 0)"""
SEAL = "INSERT INTO yearbook_seal (year, sealed_at, revision) VALUES (?, 2, ?)"


@pytest.fixture(autouse=True)
def isolated_db(tmp_path, monkeypatch):
    monkeypatch.setattr(config, 'DB_PATH', tmp_path / 'yearbook.db')


def test_old_database_and_repeated_bot_web_initialization_keep_data():
    with closing(sqlite3.connect(config.DB_PATH)) as old, old:
        old.execute('CREATE TABLE user_assets (user_id TEXT PRIMARY KEY, points INTEGER DEFAULT 0)')
        old.execute('INSERT INTO user_assets VALUES (?, ?)', ('11', 7))

    with transaction() as conn:
        conn.execute(WALL, (2026, '11', 'entry'))
        conn.execute(PROGRESS, (2026, '11', 'game'))
        conn.execute(SEAL, (2026, 'a' * 32))
    with pytest.raises(sqlite3.ProgrammingError):
        conn.execute('SELECT 1')

    db = DbManager()
    with closing(db.conn):
        assert db.points.get('11') == 7
        assert db.guestbook.list_entries('11')['total'] == 0
        db.guestbook.post_entry('11', '社区留言')
    with transaction() as conn:
        assert conn.execute('SELECT user_id, image, image_sha256, offline_consent FROM yearbook_wall').fetchall() == [
            ('11', None, None, 0)]
        assert conn.execute('SELECT game, step FROM yearbook_progress').fetchall() == [('game', 0)]
        assert conn.execute('SELECT revision FROM yearbook_seal').fetchall() == [('a' * 32,)]
        assert conn.execute('SELECT content FROM guestbook_entries').fetchall() == [('社区留言',)]


@pytest.mark.parametrize('legacy_polls', [False, True])
def test_failed_schema_upgrade_does_not_commit_partial_yearbook_tables(legacy_polls):
    with closing(sqlite3.connect(config.DB_PATH)) as old:
        if legacy_polls:  # 旧投票迁移会在年报建表前显式提交一次。
            old.executescript('''
                CREATE TABLE forum_posts (id INTEGER PRIMARY KEY, pinned, created_at, notified_at, poll_allow_multi);
                CREATE TABLE forum_poll_options (id INTEGER PRIMARY KEY, post_id, text, ord);
                CREATE TABLE forum_poll_votes (post_id, option_id, user_id, created_at);
            ''')
        old.execute('CREATE TABLE legacy (id INTEGER)')
        old.execute('CREATE INDEX yearbook_progress ON legacy(id)')
    with pytest.raises(sqlite3.OperationalError, match='yearbook_progress'):
        DbManager()
    with closing(sqlite3.connect(config.DB_PATH, timeout=0)) as old:
        old.execute('BEGIN IMMEDIATE')
        assert not old.execute("SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'yearbook_%'").fetchall()


@pytest.mark.parametrize('insert', [WALL, PROGRESS, SEAL], ids=['wall', 'progress', 'seal'])
def test_concurrent_creates_have_one_winner(insert):
    with transaction():
        pass  # 先完成建库，再让两个独立请求同时写入。
    barrier = Barrier(2)

    def attempt(key):
        params = (2026, key) if insert == SEAL else (2026, '11', key)
        barrier.wait(timeout=5)
        try:
            with transaction() as conn:
                conn.execute(insert, params)
        except sqlite3.IntegrityError:
            return False
        return True

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sum(pool.map(attempt, ['a' * 32, 'b' * 32])) == 1


def test_account_year_scope_and_globally_unique_entry():
    with transaction() as conn:
        for year, user, key in [(2026, '11', 'a'), (2026, '12', 'b'), (2027, '11', 'c')]:
            conn.execute(WALL, (year, user, key))
            conn.execute(PROGRESS, (year, user, key))
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(WALL, (2027, '12', 'a'))
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute('UPDATE yearbook_wall SET image = ?', ('orphan',))
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute('UPDATE yearbook_wall SET offline_consent = ?', (2,))


def test_commit_failure_rolls_back_and_closes():
    conn = None
    with pytest.raises(sqlite3.IntegrityError, match='FOREIGN KEY'):
        with transaction() as conn:
            conn.execute(SEAL, (2026, 'a' * 32))
            conn.execute('PRAGMA defer_foreign_keys=ON')
            conn.execute('INSERT INTO guestbook_likes VALUES (?, ?, ?)', (1, 11, '2026-12-30'))
    assert conn is not None
    with pytest.raises(sqlite3.ProgrammingError):
        conn.execute('SELECT 1')
    with transaction() as conn:
        assert not conn.execute('SELECT * FROM yearbook_seal').fetchall()


def test_lock_before_read_and_rollback_on_late_failure():
    conn = None
    with pytest.raises(RuntimeError, match='版次'):
        with transaction() as conn:
            assert conn.in_transaction
            with closing(sqlite3.connect(config.DB_PATH, timeout=0)) as rival:
                with pytest.raises(sqlite3.OperationalError, match='locked'):
                    rival.execute('BEGIN IMMEDIATE')
            conn.execute(WALL, (2026, '11', 'entry'))
            conn.execute(PROGRESS, (2026, '11', 'game'))
            conn.execute(SEAL, (2026, 'a' * 32))
            raise RuntimeError('版次已变更')
    assert conn is not None
    with pytest.raises(sqlite3.ProgrammingError):
        conn.execute('SELECT 1')
    with transaction() as conn:
        assert not conn.execute('SELECT * FROM yearbook_wall').fetchall()
        assert not conn.execute('SELECT * FROM yearbook_progress').fetchall()
        assert not conn.execute('SELECT * FROM yearbook_seal').fetchall()
