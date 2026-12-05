"""코드맵 만들기 — git 이 추적하는 소스 파일의 머리말 첫 줄과 밖에서 쓰는 이름을 뽑아 docs/코드맵.md 를 쓴다.

    python scripts/codemap.py          # docs/코드맵.md 를 다시 쓴다 (작업 폴더의 파일을 읽는다)
    python scripts/codemap.py --index  # 커밋에 올라갈 내용(git 인덱스)을 읽는다 — 커밋 훅이 쓴다
    python scripts/codemap.py --check  # 낡았으면 종료 코드 1 (파일은 건드리지 않는다)

훅이 --index 로 읽는 까닭: 여러 세션이 같은 폴더를 고친다. 작업 폴더를 읽으면 남이 아직 커밋하지 않은
이름이 내 커밋의 코드맵에 섞인다.

커밋할 때 .githooks/pre-commit 이 부른다. 코드맵은 손으로 고치지 않는다 — 파일 설명을 바꾸려면
그 파일 맨 위 머리말(파이썬 docstring, JS `//` 주석)의 첫 줄을 고친다. 폴더 설명은 아래 FOLDERS.
"""
from __future__ import annotations

import ast
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "코드맵.md"

# 폴더 → 한 줄 설명. 여기 없는 폴더의 소스 파일은 「그 밖」에 모인다. 순서대로 나온다
FOLDERS: list[tuple[str, str]] = [
    ("plugins/kokkengMangaViewer", "Manga Utilities — Stash 안 만화 뷰어 화면(main.js)과 새 갤러리 자동 스크랩 훅"),
    ("plugins/SoftDelete", "지우기 대신 숨기기 — 화면 버튼과 작업"),
    ("plugins/tagsPanel", "태그 패널 화면"),
    ("plugins/FilenameAutoTagger", "파일 이름으로 태그 달기"),
    ("plugins/ClaudeViewer", "옛 뷰어 — 설치본에서는 지움"),
    ("scripts", "리포 관리 도구"),
]
SKIP: set[str] = set()
EXTS = {".py", ".js", ".mjs", ".ps1", ".cs"}   # .ps1·.cs — 실행 파일 런처 같은 작은 도구 (머리말 첫 줄만 쓴다)
MAX_NAMES = 14                            # 한 칸에 보여 줄 이름 수 — 넘으면 「외 N개」
BIG_CLASS = 25                            # 메서드가 이보다 많은 클래스는 갈래 표를 따로 낸다
MIN_GROUP = 3                             # 같은 머리말을 쓰는 메서드가 이만큼 모이면 갈래로 친다


USE_INDEX = "--index" in sys.argv
_TEXT: dict[str, str] = {}                # 경로 → 내용 (--index 일 때 한꺼번에 채운다)


def tracked() -> list[str]:
    out = subprocess.run(["git", "-c", "core.quotepath=false", "ls-files"], cwd=ROOT,
                         capture_output=True, text=True, encoding="utf-8", check=True).stdout
    paths = sorted(p for p in out.splitlines() if Path(p).suffix in EXTS and p not in SKIP)
    if USE_INDEX:
        _load_index(paths)
    else:
        _TEXT.update((p, (ROOT / p).read_text(encoding="utf-8-sig")) for p in paths if (ROOT / p).is_file())
    return [p for p in paths if _TEXT.get(p, "").strip()]          # 빈 파일(__init__.py 등)은 뺀다


def _load_index(paths: list[str]):
    """인덱스에 올라 있는 내용을 git 한 번으로 읽는다."""
    lf, crlf = chr(10), chr(13) + chr(10)
    ask = "".join(f":{p}{lf}" for p in paths).encode("utf-8")
    raw = subprocess.run(["git", "cat-file", "--batch"], cwd=ROOT, input=ask, capture_output=True, check=True).stdout
    pos = 0
    for p in paths:
        end = raw.index(lf.encode(), pos)
        head = raw[pos:end].split()
        pos = end + 1
        # 있으면 "<해시> blob <크기>", 없으면 "<물은 이름> missing" — 이름에 빈칸이 있을 수 있어 끝 낱말로 가른다
        if len(head) != 3 or head[1] != b"blob" or not head[2].isdigit():
            continue
        size = int(head[2])
        _TEXT[p] = raw[pos:pos + size].decode("utf-8-sig", "replace").replace(crlf, lf)
        pos += size + 1


def first_line(text: str | None) -> str:
    for ln in (text or "").splitlines():
        if ln.strip():
            return ln.strip()
    return ""


def read_py(p: str):
    """(머리말 첫 줄, 밖에서 쓰는 이름들, 큰 클래스 {이름: [메서드]})"""
    try:
        tree = ast.parse(_TEXT[p])
    except SyntaxError as e:             # 쓰다 만 파일 하나 때문에 커밋이 막히면 안 된다 — 표에 적고 넘어간다
        print(f"코드맵: {p} 를 읽지 못했어요 (문법 오류, {e.lineno}번째 줄)", file=sys.stderr)
        return "(문법 오류 — 읽지 못함)", [], {}
    names, big = [], {}
    for n in tree.body:
        if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and not n.name.startswith("_"):
            names.append(n.name)
        if isinstance(n, ast.ClassDef):
            methods = [m.name for m in n.body if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef))]
            if len(methods) >= BIG_CLASS:
                big[n.name] = methods
    return first_line(ast.get_docstring(tree)), names, big


_JS_NAME = re.compile(r"^(?:export\s+)?(?:async\s+)?(?:function\s*\*?\s*|class\s+)([A-Za-z_$][\w$]*)", re.M)


_CS_NAME = re.compile(r"^\s*(?:(?:public|internal|static|sealed|partial)\s+)*class\s+([A-Za-z_]\w*)", re.M)
_PS_NAME = re.compile(r"^function\s+([A-Za-z][\w-]*)", re.M | re.I)


def read_js(p: str):
    """JS·C#·PowerShell — 맨 위 주석 첫 줄(JS·C# 는 `//`, PowerShell 은 `#`)과 밖에서 보이는 이름."""
    text = _TEXT[p]
    mark = "#" if p.endswith(".ps1") else "//"
    pat = _PS_NAME if p.endswith(".ps1") else _CS_NAME if p.endswith(".cs") else _JS_NAME
    head = ""
    for ln in text.splitlines():
        s = ln.strip()
        if not s or s.startswith("#!"):
            continue
        if s.startswith(mark):
            head = s.lstrip(mark[0]).strip()
            if head:
                break
            continue
        break
    return head, pat.findall(text), {}


def cell(s: str) -> str:
    return s.replace("|", "\\|")


def names_cell(names: list[str], limit: int | None = MAX_NAMES) -> str:
    shown = ", ".join(f"`{n}`" for n in names[:limit])
    rest = len(names) - limit if limit else 0
    return shown + (f" 외 {rest}개" if rest > 0 else "")


def groups(methods: list[str]) -> tuple[list[str], list[tuple[str, int]], int]:
    """공개 메서드, 머리말 갈래(이름, 개수), 갈래에 안 든 숨은 메서드 수."""
    public = [m for m in methods if not m.startswith("_")]
    count: dict[str, int] = {}
    for m in methods:
        if m.startswith("_") and not m.startswith("__"):
            head = m[1:].split("_", 1)[0]
            if "_" in m[1:]:
                count[head] = count.get(head, 0) + 1
    grouped = sorted(((f"_{h}_*", c) for h, c in count.items() if c >= MIN_GROUP), key=lambda x: (-x[1], x[0]))
    hidden = sum(1 for m in methods if m.startswith("_") and not m.startswith("__"))
    return public, grouped, hidden - sum(c for _, c in grouped)


def build() -> str:
    files = tracked()
    known = [f for f, _ in FOLDERS]
    by_folder: dict[str, list[str]] = {f: [] for f in known}
    others: list[str] = []
    for p in files:
        folder = Path(p).parent.as_posix()
        (by_folder[folder] if folder in by_folder else others).append(p)

    L = ["# 코드맵 — 어디를 건드리나", "",
         "*`python scripts/codemap.py` 가 코드에서 뽑아 쓴다. 손으로 고치지 않는다 — 커밋할 때 자동으로 다시 만들어진다.*",
         "*파일 설명은 그 파일 맨 위 머리말의 첫 줄이다. 설명이 낡았으면 머리말을 고친다.*",
         "",
         "기능별로 무엇을 지켜야 하는지는 `docs/specs/` 에 있다.",
         "",
         "## 폴더", "", "| 폴더 | 무엇 | 파일 |", "|------|------|------|"]
    for folder, what in FOLDERS:
        if by_folder[folder]:
            L.append(f"| `{folder}/` | {cell(what)} | {len(by_folder[folder])} |")
    if others:
        L.append(f"| 그 밖 | 위 폴더에 들지 않는 소스 | {len(others)} |")

    bigs: list[tuple[str, str, list[str]]] = []
    no_head: list[str] = []

    def table(title: str, what: str, paths: list[str], show_names: bool):
        L.extend(["", f"## {title}", ""])
        if what:
            L.extend([what, ""])
        L.extend(["| 파일 | 무엇 | 밖에서 쓰는 이름 |", "|------|------|------------------|"] if show_names
                 else ["| 파일 | 무엇 |", "|------|------|"])
        for p in paths:
            head, names, big = read_py(p) if p.endswith(".py") else read_js(p)
            if not head:
                no_head.append(p)
            for cls, methods in big.items():
                bigs.append((p, cls, methods))
            row = f"| `{Path(p).name}` | {cell(head) or '(머리말 없음)'} |"
            L.append(row + (f" {names_cell(names)} |" if show_names else ""))

    for folder, what in FOLDERS:
        if by_folder[folder]:
            table(f"`{folder}/`", what, by_folder[folder], show_names=not False)
    if others:
        L.extend(["", "## 그 밖", "", "| 파일 | 무엇 |", "|------|------|"])
        for p in others:
            head, _names, big = read_py(p) if p.endswith(".py") else read_js(p)
            if not head:
                no_head.append(p)
            for cls, methods in big.items():
                bigs.append((p, cls, methods))
            L.append(f"| `{p}` | {cell(head) or '(머리말 없음)'} |")

    if bigs:
        L.extend(["", "## 큰 클래스 속 갈래", "",
                  "메서드가 많은 클래스는 이름 머리말로 갈래를 찾는다. 갈래 이름으로 검색하면 그 기능의 코드가 모여 나온다.", ""])
        for p, cls, methods in bigs:
            public, grouped, loose = groups(methods)
            L.extend([f"### `{cls}` (`{p}`) — 메서드 {len(methods)}개", "",
                      f"- 밖에서 부르는 것 {len(public)}개: {names_cell(public, None)}"])
            if grouped:
                L.append("- 숨은 메서드 갈래: " + ", ".join(f"`{g}` {c}개" for g, c in grouped))
            L.extend([f"- {'갈래에 들지 않는 ' if grouped else ''}숨은 메서드 {loose}개", ""])
        if L[-1] == "":
            L.pop()

    if no_head:
        L.extend(["", "## 머리말이 없는 파일", "",
                  "아래 파일은 맨 위에 「무엇을 하는 파일인지」 한 줄이 없다. 넣으면 이 표에서 빠진다.", ""])
        L.extend(f"- `{p}`" for p in no_head)
    return "\n".join(L) + "\n"


def main() -> int:
    text = build()
    old = OUT.read_text(encoding="utf-8") if OUT.is_file() else ""
    if "--check" in sys.argv:
        if text != old:
            print("docs/코드맵.md 가 낡았어요 — python scripts/codemap.py 로 다시 만드세요")
            return 1
        return 0
    if text != old:
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(text, encoding="utf-8", newline="\n")
        print("docs/코드맵.md 를 다시 썼어요")
    return 0


if __name__ == "__main__":
    sys.exit(main())
