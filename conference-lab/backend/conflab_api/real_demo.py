"""Load real public talks (demo packs) into the database.

    # one talk, in its own room 105 (11:00–11:20), before the full program is loaded
    python -m conflab_api.real_demo data.nosync/conflab.db data.nosync/real_demo_pack.json
    # the real program, using one pack per deck
    python -m conflab_api.real_demo data.nosync/conflab.db --program data.nosync/real_packs
    # only rooms 101·102 (the first 20 decks); 103·104 stay fictional. --expansion-only adds 103–105 later
    python -m conflab_api.real_demo data.nosync/conflab.db --program data.nosync/real_packs --base-only

Packs come from `python -m conflab export-demo` in prototype/ (one file per deck; for --program,
<dir>/<deck_id>.json for every deck in PROGRAM). Run the seed first. Running either form again gives
the same result.
"""
import argparse
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

from conflab_db import _q, conference, demo, open_db, seed
from conflab_db.errors import ValidationError

SLOT = ("11:00", "11:20")  # 개회(09:30–10:00)와 점심(12:00) 사이, 다른 방 세션과 겹쳐도 되는 별도 방(105호)

# 실제 프로그램의 기존 101·102호와 확장한 103·104·105호.
# 세션 안 순서대로 발표 칸에 들어간다. 덱 ID는 eval/decks.tsv와 같다.
# (방, 세션 시작, 방 주제, 세션 이름, 덱 ID 목록)
PROGRAM = [
    ("101", "10:00", "KV cache · LLM 서빙", "KV cache 재사용",
     ["cacheslide-fast26", "epic-icml25", "kvlink-neurips25", "contextpilot-mlsys26", "spanqueries-mlsys26"]),
    ("101", "14:20", "KV cache · LLM 서빙", "KV cache 저장 · 메모리",
     ["mooncake-fast25", "impress-fast25", "infinigen-osdi24", "dejavu-icml24", "marconi-mlsys25"]),
    ("102", "10:00", "에이전트 · 캐시 시스템", "에이전트 서빙",
     ["lragent-icml26", "flashagents-mlsys26", "sessionaware-neurips25", "hippocampus-mlsys26", "gencache-neurips25"]),
    ("102", "14:20", "에이전트 · 캐시 시스템", "배치 · 캐시 시스템",
     ["batchllm-mlsys26", "ppd-icml26", "cachecatalyst-nsdi26", "streamcache-atc24", "3lcache-fast25"]),
    ("103", "10:00", "ML", "미분 가능 최적화",
     ["optnet-icml17", "icnn-icml17", "diffmpc-neurips18"]),
    ("103", "11:00", "ML", "최적수송 · 확률분포",
     ["rcpm-icml21", "amortizedot-neurips23"]),
    ("103", "14:20", "ML", "강화학습 · 최적제어",
     ["optimalcontrol-icml23", "svg-l4dc21"]),
    ("104", "10:00", "NLP", "검색 결합 언어모델",
     ["retrieval-architecture-acl23", "retrieval-training-acl23", "retrieval-applications-acl23"]),
    ("104", "11:00", "NLP", "다국어 · 번역 평가",
     ["retrieval-multilingual-acl23", "mt-eval-eamt26"]),
    ("104", "14:20", "NLP", "연구 과제 · 윤리",
     ["retrieval-challenges-acl23", "ethics-eacl23"]),
    ("105", "10:00", "VLM", "멀티모달 구조 · 모달리티",
     ["mllm-architecture-cvpr24", "mllm-modality-cvpr24"]),
    ("105", "11:00", "VLM", "지시 학습 · 효율화",
     ["mllm-instruction-cvpr24", "mllm-efficiency-cvpr24"]),
    ("105", "14:20", "VLM", "시각 추론 · 환각",
     ["mllm-reasoning-cvpr24", "mllm-hallucination-cvpr24"]),
]


def _end(start: str, count: int) -> str:
    return (datetime.fromisoformat(start) + timedelta(minutes=seed.TALK_MINUTES * count)).isoformat(timespec="minutes")


def _room(conn, conf_id: int, code: str) -> dict | None:
    return _q.one(conn, "SELECT * FROM room WHERE conference_id = ? AND code = ?", (conf_id, code))


def _remove_standalone_session(conn, room: dict | None, day: str) -> None:
    if room is None or room["track"] != "실제 공개 발표자료":
        return
    _q.run(conn, """DELETE FROM session WHERE room_id = ? AND name = ? AND starts_at = ? AND ends_at = ?
                   AND NOT EXISTS (SELECT 1 FROM talk WHERE session_id = session.id AND demo_label IS NULL)""",
           (room["id"], demo.DEMO_SESSION, f"{day}T{SLOT[0]}", f"{day}T{SLOT[1]}"))
    _q.run(conn, "DELETE FROM room WHERE id = ? AND NOT EXISTS (SELECT 1 FROM session WHERE room_id = room.id)",
           (room["id"],))


def _prepare_expansion(conn, actor_id: int, conf: dict, rows: list[tuple]) -> None:
    """Split the seeded sessions and move the six remaining slots to room 105."""
    room105 = _room(conn, conf["id"], "105")
    if room105 is not None:
        if room105["track"] != "VLM":
            raise ValidationError("105호에 별도 세션이 있습니다.")
        return  # The expanded layout already exists. load_program checks the slot counts.

    day = conf["start_date"]
    sources = {}
    for code in ("103", "104"):
        room = _room(conn, conf["id"], code)
        if room is None:
            raise ValidationError(f"{code}호 시드가 없습니다.")
        sessions = conn.execute("SELECT * FROM session WHERE room_id = ? ORDER BY starts_at", (room["id"],)).fetchall()
        if [s["starts_at"] for s in sessions] != [f"{day}T10:00", f"{day}T14:20"]:
            raise ValidationError(f"{code}호 시드 세션과 시간이 다릅니다.")
        for session in sessions:
            talks = conn.execute("SELECT * FROM talk WHERE session_id = ? ORDER BY starts_at, id",
                                 (session["id"],)).fetchall()
            if len(talks) != 5 or any(t["demo_label"] is not None for t in talks):
                raise ValidationError(f"{code}호에 다섯 개의 가상 발표가 필요합니다.")
            sources[code, session["starts_at"][-5:]] = (session, talks)

    room105 = conference.add_room(conn, actor_id, conf["id"], code="105", name="105호", floor="1층", track="VLM")
    vlm_talks = sources["103", "14:20"][1][2:] + sources["104", "14:20"][1][2:]
    for code, start, _, name, decks in rows:
        starts_at = f"{day}T{start}"
        ends_at = _end(starts_at, len(decks))
        if (code, start) in sources:
            session, _ = sources[code, start]
            _q.run(conn, "UPDATE session SET ends_at = ? WHERE id = ?", (ends_at, session["id"]))
            continue
        room = room105 if code == "105" else _room(conn, conf["id"], code)
        session = conference.add_session(conn, actor_id, room["id"], name=name, starts_at=starts_at, ends_at=ends_at)
        if code == "105":
            moved, vlm_talks = vlm_talks[:len(decks)], vlm_talks[len(decks):]
        else:
            moved = sources[code, "10:00"][1][3:]
        for i, talk in enumerate(moved):
            _q.run(conn, "UPDATE talk SET session_id = ?, starts_at = ?, ends_at = ? WHERE id = ?",
                   (session["id"], _end(starts_at, i), _end(starts_at, i + 1), talk["id"]))


BASE_ROOMS = ("101", "102")


def _program_rows(expansion_only: bool, base_only: bool = False) -> list[tuple]:
    if expansion_only:
        return [row for row in PROGRAM if row[0] not in BASE_ROOMS]
    if base_only:
        return [row for row in PROGRAM if row[0] in BASE_ROOMS]
    return list(PROGRAM)


def program_decks(*, expansion_only: bool = False, base_only: bool = False) -> list[str]:
    return [d for *_, decks in _program_rows(expansion_only, base_only) for d in decks]


def _require_original_program(conn, conf: dict) -> None:
    for code, start, track, name, decks in PROGRAM[:4]:
        room = _room(conn, conf["id"], code)
        if room is not None and room["track"] == track:
            session = _q.one(conn, "SELECT id FROM session WHERE room_id = ? AND starts_at = ? AND name = ?",
                             (room["id"], f"{conf['start_date']}T{start}", name))
            if session is not None:
                counts = _q.one(conn, "SELECT COUNT(*) AS total, COUNT(demo_label) AS real FROM talk WHERE session_id = ?",
                                (session["id"],))
                if counts["total"] == counts["real"] == len(decks):
                    continue
        raise ValidationError(f"{code}호 {start}에 기존 실제 프로그램이 없습니다.")


def load_program(conn, actor_id: int, conf: dict, packs: dict[str, dict], *,
                 expansion_only: bool = False, base_only: bool = False) -> list[tuple[int, str]]:
    """Replace the PROGRAM slots with their packs. Call inside `with conn:`. Returns [(talk id, deck id)].

    base_only fills rooms 101·102 and leaves the seeded 103·104 as they are (no room 105).
    """
    if expansion_only and base_only:
        raise ValueError("expansion_only and base_only exclude each other")
    day = conf["start_date"]
    if expansion_only:
        _require_original_program(conn, conf)
    _remove_standalone_session(conn, _room(conn, conf["id"], demo.DEMO_ROOM), day)
    expansion = [] if base_only else [row for row in PROGRAM if row[0] not in BASE_ROOMS]
    if expansion:
        _prepare_expansion(conn, actor_id, conf, expansion)
    done = []
    changed = False
    for code, start, track, name, decks in _program_rows(expansion_only, base_only):
        room = _q.get(conn, "SELECT * FROM room WHERE conference_id = ? AND code = ?", (conf["id"], code), "room")
        session = _q.get(conn, "SELECT * FROM session WHERE room_id = ? AND starts_at = ?", (room["id"], f"{day}T{start}"),
                         "session")
        talks = conn.execute("SELECT id, demo_label FROM talk WHERE session_id = ? ORDER BY starts_at, id",
                             (session["id"],)).fetchall()
        if len(talks) != len(decks):
            raise ValidationError(f"room {code} {start}: {len(talks)} talks for {len(decks)} decks")
        if room["track"] != track:
            _q.run(conn, "UPDATE room SET track = ? WHERE id = ?", (track, room["id"]))
        if session["name"] != name:
            _q.run(conn, "UPDATE session SET name = ? WHERE id = ?", (name, session["id"]))
        for row, deck_id in zip(talks, decks):
            pack = packs[deck_id]
            source = pack["talk"]
            existing = row["demo_label"] and _q.one(
                conn, "SELECT id, ai_processing FROM material WHERE talk_id = ? AND file_path = ? AND sha256 = ?",
                (row["id"], source.get("source_url", ""), source.get("sha256", "0" * 64)))
            if not existing:
                if row["demo_label"]:
                    raise ValidationError(f"room {code} {start}: already has another real pack in slot {row['id']}")
                demo.replace_talk(conn, actor_id, row["id"], pack)
                changed = True
            elif code not in BASE_ROOMS and existing["ai_processing"] != demo.ai_processing(pack):
                raise ValidationError(f"room {code} {start}: AI setting differs for {deck_id}")
            done.append((row["id"], deck_id))
    # 지난 추천의 이유는 바뀌기 전 발표를 가리킬 수 있다
    if changed:
        _q.run(conn, "DELETE FROM recommendation_run WHERE conference_id = ?", (conf["id"],))
    return done


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("db", type=Path)
    p.add_argument("pack", type=Path, nargs="?", help="한 건만 105호에 넣을 묶음")
    p.add_argument("--program", type=Path, metavar="DIR", help="실제 발표 프로그램: DIR/<deck_id>.json")
    p.add_argument("--expansion-only", action="store_true", help="101·102호가 이미 실제 프로그램일 때 103·104·105호만 반영")
    p.add_argument("--base-only", action="store_true",
                   help="101·102호(덱 20개)만 반영. 103·104호는 가상 그대로 두고, 나중에 --expansion-only로 넓힐 수 있음")
    p.add_argument("--slug", default=conference.DEMO_SLUG)
    args = p.parse_args(argv)
    if (args.pack is None) == (args.program is None):
        p.error("give either a pack file or --program DIR")
    if (args.expansion_only or args.base_only) and args.program is None:
        p.error("--expansion-only and --base-only require --program")
    if args.expansion_only and args.base_only:
        p.error("give either --expansion-only or --base-only")
    if not args.db.exists():
        print(f"{args.db} not found (run python -m conflab_db.seed first)", file=sys.stderr)
        return 2
    if args.program is not None:
        deck_ids = program_decks(expansion_only=args.expansion_only, base_only=args.base_only)
        missing = [d for d in deck_ids if not (args.program / f"{d}.json").exists()]
        if missing:  # 일부만 바꾸면 실제·가상이 섞인 세션이 생기므로 하나라도 없으면 아무것도 바꾸지 않는다
            print(f"missing packs in {args.program}: {', '.join(missing)}", file=sys.stderr)
            return 2
        packs = {d: json.loads((args.program / f"{d}.json").read_text(encoding="utf-8")) for d in deck_ids}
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
        try:
            with conn:
                conn.execute("BEGIN IMMEDIATE")
                done = load_program(conn, org["user_id"], conf, packs, expansion_only=args.expansion_only,
                                    base_only=args.base_only)
        except ValidationError as e:
            print(str(e), file=sys.stderr)
            return 2
        n_slides = sum(len(packs[d]["slides"]) for _, d in done)
        n_items = sum(len(packs[d].get("analysis", {}).get("items", [])) for _, d in done)
        n_sum = sum(1 for _, d in done if packs[d].get("analysis", {}).get("summary"))
        print(f"real program: {len(done)} talks · {n_slides} slides · prepared results {n_items} items · "
              f"{n_sum} summaries")
        return 0
    day = conf["start_date"]
    try:
        with conn:
            conn.execute("BEGIN IMMEDIATE")
            talk_id = demo.import_pack(conn, org["user_id"], conf["id"], pack,
                                       starts_at=f"{day}T{SLOT[0]}", ends_at=f"{day}T{SLOT[1]}")
    except ValidationError as e:
        print(str(e), file=sys.stderr)
        return 2
    print(f"demo talk {talk_id}: {pack['talk']['title']} · {len(pack['slides'])} slides")
    return 0


if __name__ == "__main__":
    sys.exit(main())
