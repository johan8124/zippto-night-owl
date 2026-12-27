from __future__ import annotations

import re
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]
SQL_DIR = ROOT / "sql"


def main() -> None:
    """Create the analysis views, then execute and print Q01–Q12 one by one."""
    setup_sql = (SQL_DIR / "00_create_views.sql").read_text(encoding="utf-8")
    question_sql = (SQL_DIR / "12_business_questions.sql").read_text(encoding="utf-8")

    # The setup section contains CREATE VIEW statements only. Each question block
    # starts with a line such as `-- Q1. ...` and contains one result query.
    blocks = re.split(r"(?=^-- Q\d+\.)", question_sql, flags=re.MULTILINE)
    setup_blocks = [block.strip() for block in blocks if not re.search(r"^-- Q\d+\.", block.strip())]
    question_blocks = [block.strip() for block in blocks if re.search(r"^-- Q\d+\.", block.strip())]

    if len(question_blocks) != 12:
        raise RuntimeError(f"Expected 12 question blocks; found {len(question_blocks)}.")

    con = duckdb.connect(database=":memory:")
    try:
        con.execute(setup_sql)
        for index, block in enumerate(question_blocks, start=1):
            label = block.splitlines()[0].lstrip("- ").strip()
            print(f"\n{'=' * 88}\n{label}\n{'=' * 88}")
            result = con.execute(block).fetchdf()
            print(result.to_string(index=False))
    finally:
        con.close()


if __name__ == "__main__":
    main()
