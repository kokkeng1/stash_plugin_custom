# 06 — 스태쉬mcp (StashMCP)

상태: 다리(지금 보는 것 알리기)·도구 서버·화면 명령 받기 지음. 실제 통화로는 아직 안 써 봄

## 무엇을, 왜

이 PC 의 메이드 프로그램(AI 메이드, 리포 VoiceClaude)이 주인님이 Stash 에서 지금 보는 것을 알고 옆에서 같이 이야기하고,
시키면 말로 Stash 를 다루게 한다(찾기·열기·재생 조작·별점·태그·마커·O·지우기·되살리기).
요구의 정본은 VoiceClaude `docs/specs/12-스태시연동/spec.md` 다 — 여기에는 이 리포가 맡은 몫만 적는다.

## 요구

### 화면 쪽 (stashmcp.js)

| 번호 | 요구 | 확인 |
|------|------|------|
| R1 | 1초마다 지금 화면을 보고, 보는 것이 바뀌면 바로, 그대로면 5초마다(보이는 탭만, R16) `http://127.0.0.1:8766/stash/now` 로 알린다 — 영상(번호·재생 위치·멈춤), 갤러리(번호·라이트박스 쪽 — 갤러리 전체 기준. Stash 표시는 갤러리 화면 한 페이지 묶음 안 번호라 주소 `p`·`perPage`(기본 40)로 고쳐 센다, 만화 뷰어 세로 모드면 그 표시 「n / 전체」), 이미지(번호), 웹 추천 화면, 그 밖의 화면 종류. 탭이 안 보이면 그렇다고 알린다 | 실측(헤드리스 크롬, 영상·갤러리 번호), 라이트박스 쪽은 49장 갤러리 둘째 묶음에서 34쪽(2026-12-08) |
| R2 | 프로그램이 꺼져 있으면 30초 쉬고 다시 — 콘솔 오류가 쌓이지 않게 | 미확인 |
| R3 | Stash 서버와 다른 플러그인은 고치지 않는다. 연결 허용(CSP)은 8766 하나만 | 코드 |
| R4 | 보이는 탭만 1초마다 `GET /stash/cmd` 로 메이드가 맡긴 화면 명령을 가져와 한다 — 화면 옮기기(페이지를 새로 읽지 않고 Stash 안에서), 재생·멈춤·시각 이동·앞뒤로 건너뛰기, 라이트박스 쪽 넘기기(← → 키를 한 번씩 누르고 R1 의 전체 기준 쪽을 다시 읽어 남은 만큼 — 묶음을 불러오는 동안 Stash 가 키를 버려도 맞게 간다. 끝 장이나 범위 밖이면 4초 안 움직일 때 멈추고, 새 명령이 오면 하던 이동은 그만둔다). 한 뒤 바뀐 화면을 바로 알린다 | 쪽 이동 113장 갤러리(30장 묶음)에서 1→95·→3·→113·→61, 200 은 113 에서 멈춤 실측(2026-12-08), 나머지 미확인 |
| R15 | 알림마다 보낸 시각과 까닭(바뀜·탭 보임 바뀜·명령·하트비트·탭 닫기)을 싣고, 바뀐 알림·메이드 명령·보내기 실패를 시각과 함께 브라우저 콘솔에 남긴다 — 메이드 프로그램 로그와 맞춰 보게(VoiceClaude spec 14 R11). 탭·창을 닫을 때 안 보임을 한 번 알린다 | VoiceClaude `tests/manga_live.py`(헤드리스 크롬 콘솔·탭 닫기 알림, 2026-12-08) |
| R16 | 하트비트(그대로일 때 5초마다 다시 알리기)는 보이는 탭만 한다 — 숨은 탭은 바뀔 때(숨겨지는 순간 포함)만 알린다. 프로그램은 마지막 알림 하나만 쥐어, 숨은 탭 하트비트가 보는 탭 알림을 덮었다(VoiceClaude spec 12 R36) | VoiceClaude `tests/stash_flip_live.py`(크롬 탭 둘, 12초 동안 48번 읽어 빈 적 없음 — 옛 플러그인은 46번 빔, 2026-12-09) |
| R17 | 보이는 탭에서 같은 갤러리 안 라이트박스 쪽이 바뀌면 까닭을 「page」 로 보낸다 — 프로그램이 쪽 넘김 이벤트로 받는다. 라이트박스를 열고 닫거나, 다른 갤러리로 가거나, 탭을 오가거나, 메이드 명령(R4)으로 쪽을 옮기는 동안(마지막 키 뒤 1.5초까지)은 「page」 가 아니다 | VoiceClaude `tests/stash_flip_live.py`(→ 키 5번·넘김 영역 1번 모두 이벤트, 닫았다 다시 열기·탭 오가기·명령 이동 8쪽은 없음, 2026-12-09) |

### 도구 서버 (stash_mcp.py)

| 번호 | 요구 | 확인 |
|------|------|------|
| R5 | MCP(stdio) 서버 하나에 도구를 모은다 — `look`·`info`·`find`·`open_item`·`open_search`·`player`·`set_rating`·`edit_tags`·`add_marker`·`add_o`·`delete`·`restore`·`undo`. 메이드 프로그램이 메이드 세션에만 붙인다 | `tests/test_stash_mcp.py` |
| R6 | 읽기·쓰기는 Stash GraphQL 로만. 지우기·되살리기는 softDelete 작업(runPluginOperation)으로 — 파일은 Stash 휴지통 폴더로, Stash 기록(별점·태그)은 남는다(spec 02 R10~R12) | `tests/test_stash_mcp.py` |
| R7 | id 를 빼면 메이드 프로그램 다리(`GET /stash/state`)가 아는 지금 화면의 항목이 대상이다. 화면에 항목이 없거나 종류가 다르면 쓰지 않고 「물어보세요」를 돌려준다 | `tests/test_stash_mcp.py` |
| R8 | 화면 움직이기는 다리(`POST /stash/cmd`)에 명령을 맡긴다. 항목 열기는 화면이 바뀌었는지 4초까지 보고 알린다 | 미확인 |
| R9 | 쓸 때마다 장부(`~/.stash-mcp/ledger.jsonl`)에 언제·무엇에·무엇을·이전 값·새 값을 한 줄씩 | `tests/test_stash_mcp.py` |
| R10 | `undo` 는 장부에서 아직 안 되돌린 마지막 쓰기 하나를 이전 값으로 되돌린다 — 별점·태그는 이전 값으로, 마커는 지우고, O 는 올린 만큼 내리고, 지우기는 되살린다. 같은 것을 두 번 되돌리지 않는다 | `tests/test_stash_mcp.py` |
| R11 | 태그 인자는 띄울 때 읽은 태그 목록 안에서만 고른다(enum). 출연자는 비슷한 이름(별칭 포함)도 찾고, 여럿이 비슷하면 묻는다 | `tests/test_stash_mcp.py` |
| R12 | Stash·다리가 대답하지 않거나 막히면 오류로 끊지 않고 「못 했어요: 까닭」 글을 돌려준다 | `tests/test_stash_mcp.py` |
| R13 | `look` 은 지금 화면을 글과 그림으로 돌려준다 — 그림은 메이드 프로그램 다리(`GET /stash/look`)가 Stash 에서 만든 것(영상 장면·갤러리 쪽·이미지). 볼 것이 없으면 글로 그렇다고 한다. 이미지 정보에는 그 그림이 속한 갤러리(작품) 이름도 | `tests/test_stash_mcp.py` |
| R14 | 도구는 무엇을 하든 먼저 메이드 프로그램 다리(`GET /stash/gate`)에 묻는다 — 닫혀 있거나(메이드 프로그램의 개인 모드가 꺼짐, 메이드 프로그램 spec 12 R34) 다리가 대답하지 않으면 Stash 를 읽지도 쓰지도 화면을 움직이지도 않고 「못 했어요: 까닭」을 돌려준다 | `tests/test_stash_mcp.py` |

## 하지 않는 것

- 이미지 하나만 지우기, 갤러리 라이트박스 열기 — 아직 없다. 도구가 못 한다고 말한다
- 태그 새로 만들기 — 목록은 서버를 띄울 때 한 번 읽는다

## 진입점

| 대상 | 경로 |
|------|------|
| 플러그인 | `plugins/StashMCP/StashMCP.yml`, `stashmcp.js` — 설치본 `Manager/Stash/plugins/StashMCP/`(복사) |
| 도구 서버 | `plugins/StashMCP/stash_mcp.py` — `mcp` 2.x 패키지(`MCPServer`). VoiceClaude 가 자기 환경 python 으로 설치본을 띄운다(설정 `~/.voice-claude/stash.json` `mcp_script`). 환경값 `STASH_URL`·`MAID_BRIDGE`·`STASH_MCP_LEDGER` |
| 받는 쪽 | VoiceClaude `desktop/stash_link.py`(다리), `desktop/stash_tools.py`(루나 MCP 연결), `desktop/brain.py` `_stash_arg`(Claude 메이드 등록) |
| 시험 | `uv run --no-project --with pytest --with mcp python -m pytest -q -p no:cacheprovider tests/` |
