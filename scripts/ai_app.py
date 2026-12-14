"""app 모드(키 없이 — Claude Code · Codex 같은 AI 앱이 답을 적음) 할 일 폴더 — ai.py 에서 나눔(2026-12-14 · ai 가 다시 내보냄)

- ai.call 이 그림 · 질문을 할 일 폴더(`~/.cache/chunking-lab/app-tasks/<명령 대상>` · `CHUNKING_LAB_APP_TASKS`)에 <이름>.png · .json 으로 남기고 Waiting
- AI 앱이 <이름>.answer.txt 에 답 → 다시 돌리면 그 답을 씀(빈 답 = 건너뜀) · 쓴 할 일은 치움
- 이번 실행에서 다시 묻지 않은 옛 할 일(입력에서 뺀 문서 등)은 끝에 치움 — 앱이 이번 실행 것만 읽게(R4 #9)
"""
import hashlib
import json
import os
import time
from pathlib import Path


class Waiting(Exception):
    """app 모드 — 할 일 폴더에 그림 · 질문을 남김 · AI 앱이 답을 적고 다시 돌리면 그 답을 씀(그때까지 그 칸 · 그림은 AI 없이)"""


def app_on() -> bool:
    return os.environ.get("CHUNKING_LAB_AI_APP") == "1"


def app_answer(role: str, png: bytes, prompt: str) -> dict:
    """할 일 폴더의 <이름>.answer.txt 가 있으면 그 답 · 없으면 <이름>.png · <이름>.json(무엇을 묻나)을 남기고 Waiting"""
    import ai
    folder, name = tasks_dir(), hashlib.sha256(prompt.encode() + png).hexdigest()[:20]
    answer = folder / f"{name}.answer.txt"
    if answer.exists():
        text = answer.read_text(encoding="utf-8").strip()
        if ai.CACHE != "off":  # 답은 AI 캐시에 남으므로 할 일 파일은 치움(남은 수가 정확하게)
            for f in (answer, folder / f"{name}.png", folder / f"{name}.json"):
                f.unlink(missing_ok=True)
        if not text:  # 빈 답 = AI 앱이 못 읽음 — 그 칸 · 그림은 AI 없이 · 캐시 안 함
            raise ai.Blocked("AI 앱이 답하지 않음")
        return {"text": text, "stop": "app", "in_tokens": 0, "out_tokens": 0}
    folder.mkdir(parents=True, exist_ok=True)
    if png:
        (folder / f"{name}.png").write_bytes(png)
    task = {"role": role, "image": f"{name}.png" if png else None, "question": prompt, "write_answer_to": answer.name}
    (folder / f"{name}.json").write_text(json.dumps(task, ensure_ascii=False, indent=1), encoding="utf-8")  # 다시 물을 때마다 새로 씀 = 이번 실행 표시
    raise Waiting(name)


def scope_tasks(target: Path) -> None:
    """이번 명령(파일 · 폴더) 전용 할 일 폴더 — 같은 명령을 다시 돌리면 같은 폴더 · 다른 작업의 할 일과 안 섞임(일꾼 프로세스도 물려받음)"""
    target = target.resolve()
    os.environ["CHUNKING_LAB_APP_SCOPE"] = f"{target.name}-{hashlib.sha256(str(target).encode()).hexdigest()[:8]}"
    os.environ["CHUNKING_LAB_APP_SINCE"] = str(time.time() - 1)  # 이번 실행 시작(파일 시각 반올림 여유 1초)


def tasks_dir() -> Path:
    import ai
    return Path(ai.APP_TASKS) / os.environ.get("CHUNKING_LAB_APP_SCOPE", "")


def app_pending() -> int:
    """이번 실행에서 물은 할 일 중 답을 기다리는 수(app 모드 끝에 알려 줌) — 이번에 다시 묻지 않은 옛 할 일은 치움"""
    folder, since = tasks_dir(), float(os.environ.get("CHUNKING_LAB_APP_SINCE") or 0)
    if not folder.exists():
        return 0
    waiting = 0
    for task in folder.glob("*.json"):
        if (folder / f"{task.stem}.answer.txt").exists():
            continue
        if task.stat().st_mtime >= since:
            waiting += 1
        else:  # 이번 실행에서 안 물음(문서를 뺐거나 이미 처리됨) — 앱이 읽지 않게
            task.unlink(missing_ok=True)
            (folder / f"{task.stem}.png").unlink(missing_ok=True)
    return waiting
