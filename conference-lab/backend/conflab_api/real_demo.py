"""Load a real-demo pack into the database.

    python -m conflab_api.real_demo data.nosync/conflab.db data.nosync/real_demo_pack.json

The pack comes from `python -m conflab export-demo` in prototype/. Run the seed first.
Running it again replaces the demo talk (and its saved analyses).
"""
import argparse
import json
import sys
from pathlib import Path

from conflab_db import _q, demo, open_db

SLOT = ("11:00", "11:20")  # 개회(09:30–10:00)와 점심(12:00) 사이, 다른 방 세션과 겹쳐도 되는 별도 방(105호)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("db", type=Path)
    p.add_argument("pack", type=Path)
    p.add_argument("--slug", default="acl2026-fictional")
    args = p.parse_args(argv)
    if not args.db.exists():
        print(f"{args.db} not found (run python -m conflab_db.seed first)", file=sys.stderr)
        return 2
    pack = json.loads(args.pack.read_text(encoding="utf-8"))
    conn = open_db(args.db)
    conf = _q.get(conn, "SELECT * FROM conference WHERE slug = ?", (args.slug,), "conference")
    org = _q.one(conn, "SELECT user_id FROM conference_member WHERE conference_id = ? AND role = 'organizer' ORDER BY user_id",
                 (conf["id"],))
    if org is None:
        print("no organizer in this conference", file=sys.stderr)
        return 2
    day = conf["start_date"]
    with conn:
        talk_id = demo.import_pack(conn, org["user_id"], conf["id"], pack,
                                   starts_at=f"{day}T{SLOT[0]}", ends_at=f"{day}T{SLOT[1]}")
    n_items = len(pack["analysis"].get("items", []))
    print(f"demo talk {talk_id}: {pack['talk']['title']} · {len(pack['slides'])} slides · prepared result {n_items} items "
          f"({pack['analysis']['model_id']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
