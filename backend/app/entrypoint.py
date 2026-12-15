from __future__ import annotations

import os
import subprocess
import sys
import time


def wait_for_postgres() -> None:
    if os.environ.get("WAIT_FOR_DB", "true").lower() != "true":
        return
    import psycopg

    raw = os.environ["DATABASE_URL"].replace("postgresql+psycopg://", "postgresql://", 1)
    for _ in range(40):
        try:
            with psycopg.connect(raw, connect_timeout=2) as connection:
                connection.execute("SELECT 1")
            return
        except Exception:
            time.sleep(1)
    raise SystemExit("PostgreSQL did not become ready.")


def main() -> None:
    wait_for_postgres()
    subprocess.check_call([sys.executable, "-m", "alembic", "upgrade", "head"])
    os.execv(sys.executable, [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"])


if __name__ == "__main__":
    main()
