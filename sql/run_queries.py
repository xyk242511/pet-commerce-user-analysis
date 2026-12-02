"""将 Python 清洗层导入临时 SQLite 数据库，执行对照查询。"""
from contextlib import closing
import csv
from pathlib import Path
import sqlite3
import sys


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from analysis import ANALYSIS_DATE, WINDOW_START


def run_queries(clean_path=ROOT / "output" / "orders_clean.csv"):
    with closing(sqlite3.connect(":memory:")) as db, clean_path.open(encoding="utf-8", newline="") as file:
        db.execute("""
            CREATE TABLE orders_clean (
                order_id TEXT PRIMARY KEY NOT NULL,
                user_id TEXT NOT NULL,
                order_date TEXT NOT NULL,
                category TEXT NOT NULL,
                amount_cents INTEGER NOT NULL,
                is_paid INTEGER NOT NULL
            )
        """)
        rows = csv.DictReader(file)
        fields = ["order_id", "user_id", "order_date", "category", "amount_cents", "is_paid"]
        db.executemany(
            "INSERT INTO orders_clean VALUES (?, ?, ?, ?, ?, ?)",
            (tuple(row[field] for field in fields) for row in rows),
        )
        db.execute("CREATE TABLE analysis_window (start_date TEXT NOT NULL, end_date TEXT NOT NULL)")
        db.execute("INSERT INTO analysis_window VALUES (?, ?)", (
            WINDOW_START.date().isoformat(), ANALYSIS_DATE.date().isoformat(),
        ))

        statement = ""
        query_path = Path(__file__).with_name("queries.sql")
        for line in query_path.read_text(encoding="utf-8").splitlines(keepends=True):
            if line.lstrip().startswith("--"):
                continue
            statement += line
            if sqlite3.complete_statement(statement):
                cursor = db.execute(statement)
                if cursor.description:
                    yield [col[0] for col in cursor.description], cursor.fetchall()
                statement = ""
        if statement.strip():
            raise ValueError(f"SQL 文件末尾存在未结束的语句：{query_path.name}")


if __name__ == "__main__":
    for pos, (columns, rows) in enumerate(run_queries(), 1):
        print(f"\n查询 {pos}（{len(rows)} 行）")
        print(" | ".join(columns))
        for row in rows[:12]:
            print(" | ".join("—" if value is None else str(value) for value in row))
        if len(rows) > 12:
            print("…（入口预览前 12 行，run_queries() 返回完整结果）")
