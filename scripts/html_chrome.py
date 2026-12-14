"""HTML 변환 전 손질 — 웹 페이지 틀 걸러내기(장부 P18 · 내부 기록) · 용어 없는 정의 목록 바꾸기(P19 · 내부 기록).

Docling 2.152 는 첫 제목 앞과 <footer> 만 본문 밖으로 빼서, 제목 뒤의 메뉴 · 목차 · 곁 칸이 청크가 됨(시험한 위키 문서 76개 중 16개).
변환 전에 틀 태그에 `hidden` 을 붙여 Docling 이 읽지 않게 함 · 원본 글 대조(source_text)도 같은 chrome() 으로 뺌.
Docling 2.152 는 <dd> 안의 <dl> 을 앞 <dt> 밑에서만 읽어, <dt> 없는 위키 들여쓰기(조례 「각 호」)를 통째로 버림 → 그런 <dl> 은 <ul><li> 로.
Docling 2.152 는 감춘 태그(hidden · aria-hidden · style display:none 등)를 안 읽어, 「표 보기 ▸」로 접힌 본문 표가 빠짐(G10 표 22개 중 20개) → 본문 표를 감춘 칸만 폄(P24 · 내부 기록).
"""
import re

from bs4 import BeautifulSoup, NavigableString

VERSION = "chrome-v3"  # 규칙을 바꾸면 올림 — 변환 캐시 키에 들어감
SUFFIXES = {".html", ".htm"}
ANYWHERE = "nav, [role=navigation], search, [role=search]"
OUTSIDE = "header, aside, [role=banner], [role=complementary]"  # 본문(main · article · section) 밖이고 h1 이 없을 때만
BODY = ["main", "article", "section"]
SKIP = ("script", "style", "noscript", "template", "head", "title")
TERMS, ITEMS = ":scope > dt, :scope > div > dt", ":scope > dd, :scope > div > dd"  # HTML 은 dt · dd 를 div 로 묶어도 됨
POPUP = "dialog, [role=dialog], [aria-modal]"
HIDE_STYLE = re.compile(r"(display\s*:\s*none|visibility\s*:\s*(hidden|collapse)|opacity\s*:\s*0(?![.\d]))\s*(!important)?\s*;?", re.I)
GUARD = 0.5  # 걸러낼 글이 보이는 글의 절반을 넘으면 페이지를 틀로 감싼 것으로 보고 아무것도 안 함


def chars(node) -> int:
    return sum(len(s.strip()) for s in node.find_all(string=True) if type(s) is NavigableString and not s.find_parent(SKIP))


def chrome(soup) -> tuple[list, dict]:
    """(걸러낼 태그 · 기록) — 안쪽에 겹친 태그는 바깥 하나로 셈"""
    found = soup.select(ANYWHERE) + [t for t in soup.select(OUTSIDE) if not t.find_parent(BODY) and not t.find("h1")]
    top = [t for t in found if not any(p in found for p in t.parents)]
    hidden, total = sum(chars(t) for t in top), chars(soup)
    guard = hidden > GUARD * total
    return ([] if guard else top), {"rule": VERSION, "tags": 0 if guard else len(top), "chars": 0 if guard else hidden, "of": total, "guard": guard}


def plain_lists(soup) -> int:
    """용어(dt) 없는 정의 목록을 보통 목록으로 · 바꾼 수"""
    bare = [dl for dl in soup.find_all("dl") if not dl.select(TERMS)]
    for dl in bare:
        for dd in dl.select(ITEMS):
            dd.name = "li"
        dl.name = "ul"
    return len(bare)


def hidden(tag) -> bool:
    return tag.has_attr("hidden") or str(tag.get("aria-hidden", "")).strip().lower() in ("true", "1", "yes") or bool(HIDE_STYLE.search(tag.get("style", "")))


def unfold(soup, chrome_tags: list) -> int:
    """본문 표(행 2개 이상)를 감춘 칸의 감춤 표시를 지움 · 편 태그 수 — 페이지 틀 · 팝업 안 표는 그대로"""
    skip = set(map(id, chrome_tags + soup.select(POPUP)))
    done = 0
    for table in soup.find_all("table"):
        chain = [table, *table.parents]
        if len(table.find_all("tr")) < 2 or any(id(t) in skip for t in chain):
            continue
        for t in chain:
            if getattr(t, "attrs", None) is not None and hidden(t):
                del t["hidden"], t["aria-hidden"]
                t["style"] = HIDE_STYLE.sub("", t.get("style", ""))
                done += 1
    return done


def hide(data: bytes) -> tuple[bytes, dict]:
    """틀 태그에 hidden · 용어 없는 정의 목록은 보통 목록으로 · 접힌 본문 표는 펴서 바꾼 바이트 · 할 것이 없으면 받은 바이트 그대로(결과가 전과 같게)"""
    soup = BeautifulSoup(data, "html.parser")
    tags, info = chrome(soup)
    info["dl_lists"] = plain_lists(soup)
    info["unfolded"] = unfold(soup, tags)
    if not tags and not info["dl_lists"] and not info["unfolded"]:
        return data, info
    for t in tags:
        t["hidden"] = ""
    return soup.encode("utf-8"), info  # encode 가 <meta charset> 도 utf-8 로 바꿔 씀(test_html_chrome 의 euc-kr 시험)


def report(path) -> dict | None:
    """meta 의 web_chrome(변환 캐시에서 와도 같은 값) — 웹 페이지가 아니면 None"""
    return hide(path.read_bytes())[1] if path.suffix.lower() in SUFFIXES else None
