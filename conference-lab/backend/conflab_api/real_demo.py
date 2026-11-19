"""Load real public talks (demo packs) into the database.

    # one talk, in its own room 105 (11:00–11:20)
    python -m conflab_api.real_demo data.nosync/conflab.db data.nosync/real_demo_pack.json
    # the real program: rooms 101·102 (20 talks) become real public talks, 103·104 stay fictional
    python -m conflab_api.real_demo data.nosync/conflab.db --program data.nosync/real_packs

Packs come from `python -m conflab export-demo` in prototype/ (one file per deck; for --program,
<dir>/<deck_id>.json for every deck in PROGRAM). Run the seed first. Running either form again gives
the same result.
"""
import argparse
import json
import sys
from pathlib import Path

from conflab_db import _q, demo, open_db

SLOT = ("11:00", "11:20")  # 개회(09:30–10:00)와 점심(12:00) 사이, 다른 방 세션과 겹쳐도 되는 별도 방(105호)

# 실제 프로그램: 가상 학회(seed)의 101·102호 세션 4개(20칸)를 실제 공개 발표 20개로 바꾼다.
# 수집한 덱이 모두 KV cache·LLM 서빙 주제라 주제가 맞는 두 방만 바꾸고, 103호(다국어)·104호(대화·음성)는 가상 그대로 둔다.
# 세션 안 순서대로 발표 칸에 들어간다. 덱 ID는 eval/decks.tsv와 같다.
# (방, 세션 시작, 방 주제, 세션 이름, 덱 ID 5개)
PROGRAM = [
    ("101", "10:00", "KV cache · LLM 서빙", "KV cache 재사용",
     ["cacheslide-fast26", "epic-icml25", "kvlink-neurips25", "contextpilot-mlsys26", "spanqueries-mlsys26"]),
    ("101", "14:20", "KV cache · LLM 서빙", "KV cache 저장 · 메모리",
     ["mooncake-fast25", "impress-fast25", "infinigen-osdi24", "dejavu-icml24", "marconi-mlsys25"]),
    ("102", "10:00", "에이전트 · 캐시 시스템", "에이전트 서빙",
     ["lragent-icml26", "flashagents-mlsys26", "sessionaware-neurips25", "hippocampus-mlsys26", "gencache-neurips25"]),
    ("102", "14:20", "에이전트 · 캐시 시스템", "배치 · 캐시 시스템",
     ["batchllm-mlsys26", "ppd-icml26", "cachecatalyst-nsdi26", "streamcache-atc24", "3lcache-fast25"]),
]


def program_decks() -> list[str]:
    return [d for *_, decks in PROGRAM for d in decks]


def load_program(conn, actor_id: int, conf: dict, packs: dict[str, dict]) -> list[tuple[int, str]]:
    """Replace the PROGRAM slots with their packs. Call inside `with conn:`. Returns [(talk id, deck id)]."""
    day = conf["start_date"]
    # 예전 방식(105호에 1건)으로 넣은 실제 발표는 프로그램과 겹치므로 지운다. 비면 세션·방도 지운다
    room105 = _q.one(conn, "SELECT id FROM room WHERE conference_id = ? AND code = ?", (conf["id"], demo.DEMO_ROOM))
    if room105 is not None:
        _q.run(conn, "DELETE FROM talk WHERE demo_label IS NOT NULL AND session_id IN (SELECT id FROM session WHERE room_id = ?)",
               (room105["id"],))
        _q.run(conn, "DELETE FROM session WHERE room_id = ? AND NOT EXISTS (SELECT 1 FROM talk WHERE session_id = session.id)",
               (room105["id"],))
        _q.run(conn, "DELETE FROM room WHERE id = ? AND NOT EXISTS (SELECT 1 FROM session WHERE room_id = room.id)",
               (room105["id"],))
    done = []
    for code, start, track, name, decks in PROGRAM:
        room = _q.get(conn, "SELECT * FROM room WHERE conference_id = ? AND code = ?", (conf["id"], code), "room")
        session = _q.get(conn, "SELECT * FROM session WHERE room_id = ? AND starts_at = ?", (room["id"], f"{day}T{start}"),
                         "session")
        talks = conn.execute("SELECT id FROM talk WHERE session_id = ? ORDER BY starts_at, id", (session["id"],)).fetchall()
        if len(talks) != len(decks):
            raise ValueError(f"room {code} {start}: {len(talks)} talks for {len(decks)} decks")
        _q.run(conn, "UPDATE room SET track = ? WHERE id = ?", (track, room["id"]))
        _q.run(conn, "UPDATE session SET name = ? WHERE id = ?", (name, session["id"]))
        for row, deck_id in zip(talks, decks):
            demo.replace_talk(conn, actor_id, row["id"], packs[deck_id])
            done.append((row["id"], deck_id))
    # 지난 추천의 이유는 바뀌기 전 발표를 가리킬 수 있다
    _q.run(conn, "DELETE FROM recommendation_run WHERE conference_id = ?", (conf["id"],))
    return done


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("db", type=Path)
    p.add_argument("pack", type=Path, nargs="?", help="한 건만 105호에 넣을 묶음")
    p.add_argument("--program", type=Path, metavar="DIR", help="101·102호를 실제 발표 20개로: DIR/<deck_id>.json")
    p.add_argument("--slug", default="acl2026-fictional")
    args = p.parse_args(argv)
    if (args.pack is None) == (args.program is None):
        p.error("give either a pack file or --program DIR")
    if not args.db.exists():
        print(f"{args.db} not found (run python -m conflab_db.seed first)", file=sys.stderr)
        return 2
    if args.program is not None:
        missing = [d for d in program_decks() if not (args.program / f"{d}.json").exists()]
        if missing:  # 일부만 바꾸면 실제·가상이 섞인 세션이 생기므로 하나라도 없으면 아무것도 바꾸지 않는다
            print(f"missing packs in {args.program}: {', '.join(missing)}", file=sys.stderr)
            return 2
        packs = {d: json.loads((args.program / f"{d}.json").read_text(encoding="utf-8")) for d in program_decks()}
    else:
        pack = json.loads(args.pack.read_text(encoding="utf-8"))
    conn = open_db(args.db)
    conf = _q.get(conn, "SELECT * FROM conference WHERE slug = ?", (args.slug,), "conference")
    org = _q.one(conn, "SELECT user_id FROM conference_member WHERE conference_id = ? AND role = 'organizer' ORDER BY user_id",
                 (conf["id"],))
    if org is None:
        print("no organizer in this conference", file=sys.stderr)
        return 2
    if args.program is not None:
        with conn:
            done = load_program(conn, org["user_id"], conf, packs)
        n_slides = sum(len(packs[d]["slides"]) for _, d in done)
        n_items = sum(len(packs[d]["analysis"].get("items", [])) for _, d in done)
        n_sum = sum(1 for _, d in done if packs[d]["analysis"].get("summary"))
        print(f"real program: {len(done)} talks in rooms 101·102 · {n_slides} slides · prepared results {n_items} items · "
              f"{n_sum} summaries")
        return 0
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
