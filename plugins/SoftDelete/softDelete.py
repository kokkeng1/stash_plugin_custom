import sys
import json
import os
import shutil
import sqlite3
from datetime import datetime


def log(msg, level="info"):
    levels = {"trace": b"t", "debug": b"d", "info": b"i", "warning": b"w", "error": b"e"}
    c = levels.get(level, b"i")
    line = b"\x01" + c + b"\x02" + f"{msg}\n".encode("utf-8")
    sys.stderr.buffer.write(line)
    sys.stderr.buffer.flush()


def get_db_path():
    # 플러그인 위치: {stash}/plugins/softDelete/softDelete.py
    # DB 위치:      {stash}/stash-go.sqlite
    plugin_dir = os.path.dirname(os.path.abspath(__file__))
    stash_dir  = os.path.dirname(os.path.dirname(plugin_dir))
    return os.path.join(stash_dir, "stash-go.sqlite")


def get_deletion_log_path():
    # 플러그인 폴더 밖에 둔다 — 플러그인을 다시 설치·업데이트해도 기록이 남게
    # {stash}/softDelete-deletions.jsonl — stash-recommender가 읽는다
    return os.path.join(os.path.dirname(get_db_path()), "softDelete-deletions.jsonl")


def get_trash_path():
    """Stash 설정 「휴지통 폴더」(config.yml 의 delete_trash_path). 없으면 None — 그때는 예전처럼 바로 지운다"""
    cfg = os.path.join(os.path.dirname(get_db_path()), "config.yml")
    try:
        with open(cfg, encoding="utf-8") as f:
            for line in f:
                if line.startswith("delete_trash_path:"):
                    # shortcut: 따옴표 안 이스케이프·줄 끝 주석은 풀지 않는다, Stash 가 그렇게 쓰기 시작하면 yaml 로 읽는다
                    v = line.split(":", 1)[1].strip().strip('"').strip("'")
                    return v or None
    except FileNotFoundError:
        pass    # 다른 OSError 는 올려 보낸다 — 휴지통이 켜져 있을지 모르는데 바로 지우지 않게
    return None


def move_to_trash(path, trash):
    """파일을 휴지통 폴더로 옮긴다. 같은 이름이 있으면 뒤에 번호를 붙인다"""
    os.makedirs(trash, exist_ok=True)
    base, ext = os.path.splitext(os.path.basename(path))
    dest, n = os.path.join(trash, base + ext), 1
    while os.path.exists(dest):
        dest, n = os.path.join(trash, f"{base} ({n}){ext}"), n + 1
    shutil.move(path, dest)
    return dest


def log_deletions(records):
    """삭제 직전 정보 + "추천에 반영" 여부를 한 줄씩 남긴다. 지울 때마다 덧붙이기만 한다."""
    now = datetime.now().astimezone().isoformat(timespec="seconds")
    with open(get_deletion_log_path(), "a", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps({"time": now, **r}, ensure_ascii=False) + "\n")
    return len(records)


def unlink_file_from_scene(db_path, file_paths):
    """씬-파일 연결(scenes_files)만 제거 — files/video_files 등 메타데이터는 유지"""
    conn = sqlite3.connect(db_path, timeout=10)
    try:
        cur = conn.cursor()

        for path in file_paths:
            folder_path = os.path.dirname(path)
            basename    = os.path.basename(path)

            cur.execute("""
                SELECT f.id FROM files f
                JOIN folders fo ON f.parent_folder_id = fo.id
                WHERE fo.path = ? AND f.basename = ?
            """, (folder_path, basename))

            row = cur.fetchone()
            if row:
                cur.execute("DELETE FROM scenes_files WHERE file_id = ?", (row[0],))
            else:
                log(f"DB에서 파일 레코드를 찾을 수 없음: {path}", "warning")

        conn.commit()
    finally:
        conn.close()


def main():
    try:
        raw = sys.stdin.buffer.read().decode("utf-8")
        input_data = json.loads(raw)

        args = input_data.get("args", {})

        mode = args.get("mode", "")
        if mode == "log_deletion":
            records = json.loads(args.get("records") or "[]")
            n = log_deletions(records)
            reflect = sum(1 for r in records if r.get("reflect", True))
            log(f"삭제 기록 {n}건 (추천에 반영 {reflect}건)")
            sys.stdout.write(json.dumps({"logged": n}))
            return
        if mode != "soft_delete":
            sys.stdout.write("{}")
            return

        file_paths = args.get("file_paths", [])
        if not file_paths:
            log("file_paths가 비어있습니다", "warning")
            sys.stdout.write("{}")
            return

        deleted = []
        skipped = []
        errors  = []

        # 1. 물리 파일 삭제 — Stash 휴지통 폴더가 정해져 있으면 그리로 옮긴다
        trash = get_trash_path()
        for path in file_paths:
            try:
                if not path:
                    continue
                if os.path.exists(path):
                    if trash:
                        log(f"휴지통으로 옮김: {move_to_trash(path, trash)}")
                    else:
                        os.remove(path)
                    deleted.append(path)
                else:
                    skipped.append(path)
            except Exception as e:
                log(f"파일 삭제 오류 [{path}]: {e}", "error")
                errors.append({"path": path, "error": str(e)})

        # 2. scenes_files 연결 해제 (씬 및 파일 메타데이터는 유지, 경로만 삭제)
        try:
            db_path = get_db_path()
            unlink_file_from_scene(db_path, deleted + skipped)    # 옮기기에 실패한 파일은 연결을 남긴다
        except Exception as e:
            log(f"DB 경로 연결 해제 오류: {e}", "error")
            errors.append({"path": "DB", "error": str(e)})

        if errors:
            log(f"soft delete 완료 (오류 {len(errors)}개) — 삭제 {len(deleted)}개 / 스킵 {len(skipped)}개", "warning")
        else:
            log(f"soft delete 완료 — 삭제 {len(deleted)}개 / 스킵 {len(skipped)}개")
        sys.stdout.write(json.dumps({
            "deleted": deleted,
            "skipped": skipped,
            "errors":  errors,
        }))

    except Exception as e:
        log(f"플러그인 오류: {e}", "error")
        sys.stdout.write("{}")


main()
