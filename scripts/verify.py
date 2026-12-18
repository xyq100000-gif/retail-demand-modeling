"""Query and cross-check the saved evidence without importing stocklab."""

import argparse
import csv
import json
from pathlib import Path
import sqlite3

ROOT = Path(__file__).resolve().parents[1]


def require(ok, label):
    if not ok:
        raise ValueError(label)


def load_tables(db, directory):
    def numeric(s):
        if s == "":
            return None
        try:
            return int(s)
        except ValueError:
            try:
                return float(s)
            except ValueError:
                return s

    for name in (
        "summary",
        "weeks",
        "groups",
        "projection",
        "paired",
        "switches",
        "certificates",
    ):
        for part in ("", "regional_"):
            with (directory / (part + name + ".csv")).open(encoding="utf8", newline="") as f:
                reader = csv.reader(f)
                fields = next(reader)
                require(
                    all(s.isidentifier() and s.isascii() for s in fields), "CSV field names"
                )
                if not part:
                    db.execute(
                        "CREATE TABLE "
                        + name
                        + " ("
                        + ",".join('"' + s + '"' for s in fields)
                        + ")"
                    )
                else:
                    require(
                        fields == [x[1] for x in db.execute("pragma table_info(" + name + ")")],
                        "Schema",
                    )
                db.executemany(
                    "INSERT INTO " + name + " VALUES (" + ",".join("?" * len(fields)) + ")",
                    ([numeric(x) for x in r] for r in reader),
                )
    for name, file in (
        ("catalogue", directory / "range.csv"),
        ("coverage", ROOT / "results/assortment.csv"),
    ):
        with file.open(encoding="utf8", newline="") as f:
            reader = csv.reader(f)
            fields = next(reader)
            require(all(s.isidentifier() and s.isascii() for s in fields), "Range fields")
            db.execute(
                "CREATE TABLE " + name + " (" + ",".join('"' + s + '"' for s in fields) + ")"
            )
            db.executemany(
                "INSERT INTO " + name + " VALUES (" + ",".join("?" * len(fields)) + ")",
                ([numeric(x) for x in r] for r in reader),
            )
    db.executescript((ROOT / "sql/review.sql").read_text(encoding="utf8"))


def verify(db):
    q = db.execute

    def empty(sql):
        first = q(sql).fetchone()
        require(first is None, f"Unexpected record {first} for {sql}")

    empty("SELECT * FROM conservation_errors")
    empty("SELECT * FROM bounds WHERE certified<>perfect_cost OR max_cost<>perfect_cost")
    empty(
        """SELECT * FROM (SELECT *,
          lag(price) OVER (PARTITION BY panel,stage,scenario ORDER BY week) AS prior
          FROM certificates)
          WHERE price<0 OR price>ratio OR price>prior+1 OR perfect_lost*ratio+perfect_hold<>perfect_cost"""
    )
    empty("""SELECT * FROM projection WHERE
          projected_filled_sum*100<applied*projected_demand_sum OR applied>requested
          OR projected_filled_sum>projected_demand_sum OR units<served OR week>=arrival""")
    empty("""SELECT * FROM summary JOIN bounds USING(panel,stage,scenario)
          WHERE cost<certified OR cost<>lost*ratio+holding OR served+lost<>units
          OR orders>capacity OR abs(fill*units-served)>.0005""")
    empty("""SELECT s.method FROM summary s LEFT JOIN (
             SELECT panel,stage,scenario,method,count(*) AS n,sum(lost) AS l,
             sum(holding) AS h,sum(orders) AS o,sum(units) AS u,sum(served) AS f,
             sum(zero_service) AS z,sum(active) AS a,sum(items) AS i,sum(ending) AS e
             FROM groups GROUP BY panel,stage,scenario,method
          ) USING(panel,stage,scenario,method)
          WHERE n IS NULL OR n<>3 OR l<>s.lost OR h<>s.holding OR o<>s.orders
             OR u<>s.units OR f<>s.served OR z<>s.zero_service OR a<>s.active OR i<>s.items
             OR e<>s.ending""")
    empty("""SELECT g.method FROM groups g JOIN summary s USING(panel,stage,scenario,method)
             WHERE abs(g.fill*g.units-g.served)>.0005 OR
             g.fill<>case g."group" when 'slow' then s.slow_fill when 'middle'
             then s.middle_fill when 'regular' then s.regular_fill else -1 end""")
    empty(
        """SELECT s.panel,s.stage,s.method FROM summary s LEFT JOIN (
             SELECT panel,stage,scenario,method,count(*) AS n,sum(cost) AS c,sum(lost) AS l,
             sum(units) AS u,sum(orders) AS o,sum(holding) AS h
             FROM weeks GROUP BY panel,stage,scenario,method
          ) USING(panel,stage,scenario,method)
          WHERE s.scenario='main' AND (n IS NULL OR s.cost<>c OR s.lost<>l
             OR s.units<>u OR s.orders<>o OR s.holding<>h OR n<>
             CASE WHEN s.panel='weekly' THEN 12 WHEN s.stage='development' THEN 25 ELSE 26 END)"""
    )
    lock = json.loads((ROOT / "docs/development.json").read_text(encoding="utf8"))
    for name, c in lock["costs"].items():
        entries = q(
            "SELECT method,cost FROM summary WHERE panel=? AND stage='development'", (name,)
        )
        require(dict(entries) == c, "Development scores")
    require(
        q("SELECT count(*) FROM summary WHERE scenario='main'").fetchone()[0] == 5 * 23,
        "23 policies",
    )
    require(q("SELECT count(*) FROM bounds").fetchone()[0] == 22, "Complete stress grid")
    empty("""SELECT * FROM paired p JOIN summary s ON (p.panel,p.stage,p.method,p.scenario)
             =(s.panel,s.stage,s.method,s.scenario)
             JOIN summary b ON (p.panel,p.stage,p.baseline,p.scenario)=(b.panel,b.stage,b.method,b.scenario)
             WHERE abs(1.0*(b.cost-s.cost)/b.cost-p.improvement)>0.0000001""")
    require(q("SELECT count(*) FROM changes").fetchone()[0] == 50, "Range comparisons")
    empty(
        """SELECT * FROM changes WHERE served<>original_served+development_served+recent_served
          OR units<>original_units+development_units+recent_units OR abs(fill*units-served)>.0005
          OR cost<>holding+4*(units-served) OR orders>capacity OR original_served>original_units
          OR development_served>development_units OR recent_served>recent_units OR zero_service>active
          OR rule='protected' AND incumbent_change<>0
          OR rule='frozen' AND (served<>original_served OR cost_change<>0)
          OR rule='once' AND recent_served<>0"""
    )
    empty("""SELECT c.panel FROM catalogue c JOIN coverage v USING(panel)
          WHERE v.stage='evaluation' AND (c.units<>v.all_units OR c.active<>v.active_products
          OR c.original_units<>v.fixed_units OR c.development_units<>v.prior_entrant_units
          OR c.recent_units<>v.first_seen_units)""")
    empty(
        """SELECT c.panel FROM catalogue c JOIN summary s USING(panel,method)
          WHERE s.scenario='main' AND s.stage='evaluation' AND c.rule='frozen'
          AND c.budget='original' AND (c.served<>s.served OR c.cost<>s.cost+4*(c.units-s.units))"""
    )
    for panel, method in q("SELECT panel,method FROM frontier ORDER BY panel,method"):
        require(panel in ("uk", "weekly", "export"), "Unexpected panel")
    print(
        "SQLite checks passed for",
        q("SELECT count(*) FROM weeks").fetchone()[0],
        "weekly records and",
        q("SELECT count(*) FROM summary").fetchone()[0],
        "policy totals.",
    )


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--results", type=Path, default=ROOT / "results")
    ap.add_argument("--db", type=Path, help="Create a new SQLite file for read-only analysis")
    args = ap.parse_args()
    if args.db:
        args.db.parent.mkdir(exist_ok=True, parents=True)
        args.db.touch(exist_ok=False)
    db = sqlite3.connect(args.db or ":memory:")
    try:
        load_tables(db, args.results)
        verify(db)
        db.commit()
    finally:
        db.close()


if __name__ == "__main__":
    main()
