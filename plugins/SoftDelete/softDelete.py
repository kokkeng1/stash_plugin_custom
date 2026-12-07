import sys
import json
import os
import shutil
import sqlite3
import uuid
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


def get_trash_log_path():
    """휴지통으로 옮긴 것의 장부 — 되살리기가 읽는다. 지울 때 한 줄, 되살릴 때 {"restored": key} 한 줄을 덧붙인다"""
    return os.path.join(os.path.dirname(get_db_path()), "softDelete-trash.jsonl")


def write_trash_log(entries):
    if not entries:
        return
    now = datetime.now().astimezone().isoformat(timespec="seconds")
    with open(get_trash_log_path(), "a", encoding="utf-8") as f:
        for e in entries:
            e.setdefault("time", now)
            e.setdefault("key", uuid.uuid4().hex)
            f.write(json.dumps(e, ensure_ascii=False) + "\n")


def read_trash_log():
    lines = []
    try:
        with open(get_trash_log_path(), encoding="utf-8") as f:
            for l in f:
                try:
                    lines.append(json.loads(l))
                except ValueError:      # 쓰다 끊긴 줄 하나 때문에 장부 전체를 못 읽지 않게
                    continue
    except FileNotFoundError:
        return []
    done = {l["restored"] for l in lines if "restored" in l}
    return [l for l in lines if "key" in l and l["key"] not in done]


def log_deletions(records):
    """삭제 직전 정보 + "추천에 반영" 여부를 한 줄씩 남긴다. 지울 때마다 덧붙이기만 한다."""
    now = datetime.now().astimezone().isoformat(timespec="seconds")
    with open(get_deletion_log_path(), "a", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps({"time": now, **r}, ensure_ascii=False) + "\n")
    return len(records)


def scene_links(db_path, file_paths):
    """파일 경로 → 그 파일에 이어진 영상 연결 [{scene_id, file_id, primary}] — 옮기기 전에 장부에 적으려고 미리 읽는다"""
    out = {}
    conn = sqlite3.connect(db_path, timeout=10)
    try:
        for path in file_paths:
            out[path] = [{"scene_id": sid, "file_id": fid, "primary": bool(prim)} for sid, fid, prim in conn.execute("""
                SELECT sf.scene_id, sf.file_id, sf.`primary` FROM scenes_files sf
                JOIN files f ON f.id = sf.file_id JOIN folders fo ON fo.id = f.parent_folder_id
                WHERE fo.path = ? AND f.basename = ?""", (os.path.dirname(path), os.path.basename(path))).fetchall()]
    finally:
        conn.close()
    return out


def unlink_file_from_scene(db_path, file_paths):
    """씬-파일 연결(scenes_files)만 제거 — files/video_files 등 메타데이터는 유지.
    끊은 연결을 [{scene_id, file_id, primary, path}] 로 돌려준다 — 되살리기가 그대로 다시 잇는다"""
    unlinked = []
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
                for sid, prim in cur.execute("SELECT scene_id, `primary` FROM scenes_files WHERE file_id = ?", (row[0],)).fetchall():
                    unlinked.append({"scene_id": sid, "file_id": row[0], "primary": bool(prim), "path": path})
                cur.execute("DELETE FROM scenes_files WHERE file_id = ?", (row[0],))
            else:
                log(f"DB에서 파일 레코드를 찾을 수 없음: {path}", "warning")

        conn.commit()
    finally:
        conn.close()
    return unlinked


def soft_delete_gallery(db_path, gallery_id, trash):
    """갤러리를 휴지통으로 — zip(또는 폴더)을 옮기고 갤러리-파일 연결만 끊는다. 별점·태그 같은 갤러리 기록은 남는다.
    휴지통이 없으면 되살릴 길이 없어 하지 않는다. 결과 {moved: [...], errors: [...]}"""
    if not trash:
        raise RuntimeError("Stash 휴지통 폴더(delete_trash_path)가 없어 갤러리를 부드럽게 지울 수 없어요")
    conn = sqlite3.connect(db_path, timeout=10)
    moved, errors = [], []
    try:
        cur = conn.cursor()
        zips = cur.execute("""
            SELECT gf.file_id, gf.`primary`, fo.path, f.basename FROM galleries_files gf
            JOIN files f ON f.id = gf.file_id JOIN folders fo ON fo.id = f.parent_folder_id
            WHERE gf.gallery_id = ?""", (gallery_id,)).fetchall()
        folder = cur.execute("""
            SELECT g.folder_id, fo.path FROM galleries g JOIN folders fo ON fo.id = g.folder_id
            WHERE g.id = ?""", (gallery_id,)).fetchone()
        if not zips and not folder:
            raise RuntimeError(f"갤러리 {gallery_id} 에 파일이 없어요")
        if folder:
            inner = cur.execute("""
                SELECT g.id FROM galleries g JOIN folders fo ON fo.id = g.folder_id
                WHERE g.id != ? AND (fo.path = ? OR fo.path LIKE ? ESCAPE '!')""",
                (gallery_id, folder[1], folder[1].replace("!", "!!").replace("%", "!%").replace("_", "!_") + os.sep + "%")).fetchone()
            zipped = cur.execute("""
                SELECT gf.gallery_id FROM galleries_files gf JOIN files f ON f.id = gf.file_id
                JOIN folders fo ON fo.id = f.parent_folder_id
                WHERE gf.gallery_id != ? AND (fo.path = ? OR fo.path LIKE ? ESCAPE '!')""",
                (gallery_id, folder[1], folder[1].replace("!", "!!").replace("%", "!%").replace("_", "!_") + os.sep + "%")).fetchone()
            if inner or zipped:     # 폴더째 옮기면 안의 다른 갤러리도 같이 사라진다
                raise RuntimeError(f"갤러리 폴더 안에 다른 갤러리({(inner or zipped)[0]})가 있어 폴더째 옮길 수 없어요")
        for file_id, prim, folder_path, base in zips:
            path = os.path.join(folder_path, base)
            try:
                dest = move_to_trash(path, trash)
            except Exception as e:      # 못 옮긴 파일은 연결을 남긴다
                errors.append({"path": path, "error": str(e)})
                continue
            write_trash_log([{"kind": "gallery", "id": gallery_id, "file_id": file_id, "primary": bool(prim), "path": path, "trash": dest}])
            cur.execute("DELETE FROM galleries_files WHERE gallery_id = ? AND file_id = ?", (gallery_id, file_id))
            moved.append(path)
        if folder:
            try:
                dest = move_to_trash(folder[1], trash)
                write_trash_log([{"kind": "gallery", "id": gallery_id, "folder_id": folder[0], "path": folder[1], "trash": dest}])
                cur.execute("UPDATE galleries SET folder_id = NULL WHERE id = ?", (gallery_id,))
                moved.append(folder[1])
            except Exception as e:
                errors.append({"path": folder[1], "error": str(e)})
        conn.commit()
    finally:
        conn.close()
    return {"moved": moved, "errors": errors}


def restore(db_path, kind, item_id):
    """휴지통에서 되살리기 — 파일을 원래 자리로 옮기고 끊었던 연결을 다시 잇는다.
    Stash 스캔은 끊긴 파일을 지문으로도 옛 항목에 못 잇고(연결 표를 거쳐 찾는다) 새 빈 항목을 만들기 때문에 연결은 여기서 잇는다"""
    todo = [e for e in read_trash_log() if e.get("kind") == kind and str(e.get("id")) == str(item_id)]
    if not todo:
        raise RuntimeError(f"휴지통 장부에 {kind} {item_id} 가 없어요")
    restored, errors, done = [], [], []
    conn = sqlite3.connect(db_path, timeout=10)
    try:
        cur = conn.cursor()
        owner = "scenes" if kind == "scene" else "galleries"
        if not cur.execute(f"SELECT 1 FROM {owner} WHERE id = ?", (item_id,)).fetchone():
            raise RuntimeError(f"{kind} {item_id} 는 Stash 에서 아예 지워져 되살릴 자리가 없어요 — 파일은 휴지통에 그대로 둬요")
        for e in todo:
            here, there = os.path.exists(e["path"]), os.path.exists(e["trash"])
            if here and there:
                errors.append({"path": e["path"], "error": "원래 자리에 이미 무언가 있어요"})
                continue
            if not here and not there:
                errors.append({"path": e["path"], "error": "휴지통에 파일이 없어요"})
                continue
            # 이미 돌아와 있으면(지난 되살리기가 연결 전에 멈춤, 같은 파일을 쓰는 다른 항목) 옮기지 않고 연결만 잇는다
            if there:
                os.makedirs(os.path.dirname(e["path"]), exist_ok=True)
                shutil.move(e["trash"], e["path"])
            if "folder_id" in e:
                if cur.execute("SELECT 1 FROM folders WHERE id = ?", (e["folder_id"],)).fetchone():
                    cur.execute("UPDATE galleries SET folder_id = ? WHERE id = ?", (e["folder_id"], item_id))
                else:
                    errors.append({"path": e["path"], "error": "되돌려 놨지만 Stash 정리(Clean)로 폴더 기록이 지워져 스캔이 필요해요"})
            elif cur.execute("SELECT 1 FROM files WHERE id = ?", (e["file_id"],)).fetchone():
                table, col = ("scenes_files", "scene_id") if kind == "scene" else ("galleries_files", "gallery_id")
                has_primary = cur.execute(f"SELECT 1 FROM {table} WHERE {col} = ? AND `primary` = 1", (item_id,)).fetchone()
                cur.execute(f"INSERT OR IGNORE INTO {table} ({col}, file_id, `primary`) VALUES (?, ?, ?)",
                            (item_id, e["file_id"], 0 if has_primary else 1))
            else:
                errors.append({"path": e["path"], "error": "되돌려 놨지만 Stash 정리(Clean)로 파일 기록이 지워져 스캔이 필요해요"})
            restored.append(e["path"])
            done.append({"restored": e["key"]})
        conn.commit()
    finally:
        conn.close()
    if done:
        with open(get_trash_log_path(), "a", encoding="utf-8") as f:
            for d in done:
                f.write(json.dumps(d, ensure_ascii=False) + "\n")
    return {"restored": restored, "errors": errors}


def reply(out):
    """Stash raw 플러그인 출력 모양 {"output": …} — runPluginOperation 이 output 을 돌려준다(스태쉬mcp 가 결과를 읽게)"""
    sys.stdout.write(json.dumps({"output": out}))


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
            reply({"logged": n})
            return
        if mode == "soft_delete_gallery":
            out = soft_delete_gallery(get_db_path(), int(args.get("gallery_id")), get_trash_path())
            log(f"갤러리 휴지통으로 — 옮김 {len(out['moved'])}개 / 오류 {len(out['errors'])}개")
            reply(out)
            return
        if mode == "restore":
            if args.get("kind") not in ("scene", "gallery"):
                raise ValueError("kind 는 scene 또는 gallery")
            out = restore(get_db_path(), args["kind"], int(args.get("id")))
            log(f"되살림 {len(out['restored'])}개 / 오류 {len(out['errors'])}개")
            reply(out)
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
        if args.get("require_trash"):    # 스태쉬mcp 지우기 — 되살릴 수 없게 되는 경우는 아무것도 안 하고 거절한다
            if not trash:
                raise RuntimeError("Stash 휴지통 폴더(delete_trash_path)가 정해져 있지 않아요 — 지우면 되살릴 수 없어요")
            gone = [p for p in file_paths if not p or not os.path.exists(p)]
            if gone:
                raise RuntimeError(f"디스크에 없는 파일이 있어요(드라이브가 꺼졌을 수 있어요): {gone[0]}")
        links = scene_links(get_db_path(), [p for p in file_paths if p]) if trash else {}
        for path in file_paths:
            try:
                if not path:
                    continue
                if os.path.exists(path):
                    if trash:
                        dest = move_to_trash(path, trash)
                        log(f"휴지통으로 옮김: {dest}")
                        # 옮긴 바로 뒤, DB 를 고치기 전에 장부부터 — DB 쓰기가 잠김으로 실패해도 되살릴 길이 남게
                        write_trash_log([{"kind": "scene", "id": l["scene_id"], "file_id": l["file_id"], "primary": l["primary"],
                                          "path": path, "trash": dest} for l in links.get(path, [])])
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
        reply({"deleted": deleted, "skipped": skipped, "errors": errors})

    except Exception as e:
        log(f"플러그인 오류: {e}", "error")
        sys.stdout.write(json.dumps({"error": str(e)}))


if __name__ == "__main__":
    main()
