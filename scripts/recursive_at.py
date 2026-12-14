"""LangChain Recursive 조각의 원문 자리를 정확히 — 조각 K(내부 기록).

LangChain `add_start_index` 는 자리를 다시 찾는 근사(앞 조각 끝 − 겹침 「토큰 수」를 글자 수로 빼고 find)라 같은 글이
되풀이되면 틀림. 여기서는 같은 자르기 순서(_split_text · _merge_splits · _join_docs, langchain-text-splitters 1.2.0)를
자리와 함께 따라간다. **조각 글은 LangChain 이 낸 것과 같아야만** 자리를 씀(cuts) — 다르면 None(호출하는 쪽이 locate 로).
"""

import re

from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_text_splitters.character import _split_text_with_regex


class RecursiveAt(RecursiveCharacterTextSplitter):
    def split_at(self, text: str) -> list[tuple[int, int]]:
        return self._split_at(text, 0, self._separators)

    def _split_at(self, text: str, base: int, separators: list[str]) -> list[tuple[int, int]]:
        separator, new_separators = separators[-1], []
        for i, s_ in enumerate(separators):
            if not s_:
                separator = s_
                break
            if re.search(s_ if self._is_separator_regex else re.escape(s_), text):
                separator, new_separators = s_, separators[i + 1:]
                break
        splits = _split_text_with_regex(text, separator if self._is_separator_regex else re.escape(separator),
                                        keep_separator=self._keep_separator)
        if "".join(splits) != text:  # 구분자를 버리는 설정이면 자리를 셀 수 없음
            raise ValueError("splits do not partition the text")
        final, good, pos = [], [], base
        for s in splits:
            if self._length_function(s) < self._chunk_size:
                good.append((s, pos))
            else:
                if good:
                    final += self._merge_at(good)
                    good = []
                final += [(pos, pos + len(s))] if not new_separators else self._split_at(s, pos, new_separators)
            pos += len(s)
        return final + (self._merge_at(good) if good else [])

    def _merge_at(self, splits: list[tuple[str, int]]) -> list[tuple[int, int]]:
        """_merge_splits(구분자 "" — keep_separator) 를 자리와 함께. 앞에서 빼는 규칙(겹침 · 크기)도 그대로"""
        docs, cur, total = [], [], 0
        for d, at in splits:
            n = self._length_function(d)
            if total + n > self._chunk_size:
                if cur:
                    docs.append(self._join_at(cur))
                    while total > self._chunk_overlap or (total + n > self._chunk_size and total > 0):
                        total -= self._length_function(cur[0][0])
                        cur = cur[1:]
            cur.append((d, at))
            total += n
        docs.append(self._join_at(cur))
        return [x for x in docs if x]

    def _join_at(self, cur: list[tuple[str, int]]) -> tuple[int, int] | None:
        text = "".join(d for d, _ in cur)
        if not self._strip_whitespace:
            return (cur[0][1], cur[0][1] + len(text)) if text else None
        lead, body = len(text) - len(text.lstrip()), text.strip()
        return (cur[0][1] + lead, cur[0][1] + lead + len(body)) if body else None


def cuts_of(splitter: RecursiveAt):
    """text → [(시작, 끝)] · LangChain 조각 글과 다르면(판이 바뀜 등) None"""
    def cut(text: str):
        try:
            ats = splitter.split_at(text)
        except ValueError:
            return None
        return ats if [text[a:b] for a, b in ats] == splitter.split_text(text) else None
    return cut


class Split:
    """split(text) 처럼 부르고 .cuts(text) 로 정확한 자리도 — mixed.text_parts 가 자리를 다시 찾지 않게"""

    def __init__(self, splitter: RecursiveAt):
        self.splitter, self.cuts = splitter, cuts_of(splitter)

    def __call__(self, text: str) -> list[str]:
        return self.splitter.split_text(text)
