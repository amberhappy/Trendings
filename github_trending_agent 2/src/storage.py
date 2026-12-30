import sqlite3
from .config import DB_PATH

def connect():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with connect() as conn:
        conn.execute("""
        CREATE TABLE IF NOT EXISTS snapshots (
            snapshot_date TEXT NOT NULL,
            period TEXT NOT NULL,
            rank INTEGER NOT NULL,
            full_name TEXT NOT NULL,
            url TEXT NOT NULL,
            description TEXT,
            language TEXT,
            stars_total INTEGER,
            forks_total INTEGER,
            stars_period INTEGER,
            PRIMARY KEY(snapshot_date, period, full_name)
        )
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_snapshots_period_date ON snapshots(period, snapshot_date)")
        conn.commit()

def save_repos(repos):
    with connect() as conn:
        conn.executemany("""
        INSERT INTO snapshots
        (snapshot_date, period, rank, full_name, url, description, language, stars_total, forks_total, stars_period)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(snapshot_date, period, full_name) DO UPDATE SET
          rank=excluded.rank, url=excluded.url, description=excluded.description,
          language=excluded.language, stars_total=excluded.stars_total,
          forks_total=excluded.forks_total, stars_period=excluded.stars_period
        """, [(
            r.snapshot_date.isoformat(), r.period, r.rank, r.full_name, r.url,
            r.description, r.language, r.stars_total, r.forks_total, r.stars_period
        ) for r in repos])
        conn.commit()
    return len(repos)

def get_snapshot(snapshot_date, period):
    if not snapshot_date:
        return []
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM snapshots WHERE snapshot_date=? AND period=? ORDER BY rank",
            (snapshot_date, period)
        ).fetchall()
    return [dict(row) for row in rows]

def get_previous_snapshot_date(before_date, period):
    with connect() as conn:
        row = conn.execute("""
            SELECT snapshot_date FROM snapshots
            WHERE period=? AND snapshot_date < ?
            GROUP BY snapshot_date
            ORDER BY snapshot_date DESC LIMIT 1
        """, (period, before_date)).fetchone()
    return row["snapshot_date"] if row else None

def get_weekly_reference_date(current_date):
    # Choose the most recent weekly snapshot at least seven days older.
    from datetime import date, timedelta
    cutoff = (date.fromisoformat(current_date) - timedelta(days=7)).isoformat()
    with connect() as conn:
        row = conn.execute("""
            SELECT snapshot_date FROM snapshots
            WHERE period='weekly' AND snapshot_date <= ?
            GROUP BY snapshot_date ORDER BY snapshot_date DESC LIMIT 1
        """, (cutoff,)).fetchone()
    return row["snapshot_date"] if row else None
