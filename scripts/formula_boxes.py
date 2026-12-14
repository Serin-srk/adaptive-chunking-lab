"""수식 상자 고르기 · 자를 자리(T27 · T30 · T32) — 상자는 (l, t, r, b) pt · 위가 0. 그림 · API 없이 셈만"""
PAD = 8  # pt
FRAGMENT = 60  # pt — 이보다 좁은 수식 상자는 조각으로 본다(가정 · T27)
MERGE = 0.3  # 한 상자 넓이 중 이만큼 이상이 다른 상자와 겹치면 같은 수식 자리(T28 겹침 17쌍: 같은 수식 0.31~0.76 · 맞닿은 옆 수식 0.28 이하)


def inside_share(a: tuple, b: tuple) -> float:
    """상자 a 넓이 중 b 안에 든 몫"""
    w = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    h = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    return w * h / max(1e-6, (a[2] - a[0]) * (a[3] - a[1]))


def area(b: tuple) -> float:
    return (b[2] - b[0]) * (b[3] - b[1])


def groups(boxes: list[tuple]) -> list[int]:
    """상자마다 무리의 대표(가장 큰 상자 · 같으면 앞 번호) — MERGE 이상 겹치면 같은 무리(이어서 겹쳐도)"""
    rep = list(range(len(boxes)))

    def find(i: int) -> int:
        while rep[i] != i:
            i = rep[i]
        return i
    for i, a in enumerate(boxes):
        for j, b in enumerate(boxes[:i]):
            if max(inside_share(a, b), inside_share(b, a)) >= MERGE:
                ri, rj = find(i), find(j)
                big, small = (ri, rj) if (area(boxes[ri]), -ri) > (area(boxes[rj]), -rj) else (rj, ri)
                rep[small] = big
    return [find(i) for i in range(len(boxes))]


def room(box: tuple, others) -> tuple[float, float]:
    """위 · 아래로 넓혀도 되는 끝 — 가로로 겹치는 다른 수식 상자(여유 없는 날것) 앞까지(T32: 줄 간격 좁은 스캔에서 옆 식이 들어옴)"""
    top, bottom = float("-inf"), float("inf")
    for o in others:
        if min(box[2], o[2]) > max(box[0], o[0]):  # 가로로 겹침
            if o[3] <= box[1] + PAD:
                top = max(top, o[3])
            elif o[1] >= box[3] - PAD:
                bottom = min(bottom, o[1])
    return top, bottom


def plan_boxes(boxes: list[tuple]) -> list[tuple | None]:
    """한 쪽의 수식 상자들 → 자를 상자(None = 같은 무리의 대표가 합친 자리를 읽으므로 따로 안 읽음)"""
    right, root = max(b[2] for b in boxes), groups(boxes)
    out = []
    for i, b in enumerate(boxes):
        members = [boxes[k] for k in range(len(boxes)) if root[k] == i]
        if root[i] != i:
            out.append(None)
            continue
        u = (min(m[0] for m in members), min(m[1] for m in members), max(m[2] for m in members), max(m[3] for m in members))
        if len(members) == 1 and u[2] - u[0] < FRAGMENT:
            h = u[3] - u[1]
            out.append((u[0] - PAD, u[1] - 3 * h, max(right, u[2]) + PAD, u[3] + PAD))
        else:
            top, bottom = room(u, [boxes[k] for k in range(len(boxes)) if root[k] != i])
            out.append((u[0] - PAD, min(max(u[1] - PAD, top), u[1]), u[2] + PAD, max(min(u[3] + PAD, bottom), u[3])))
    return out


def widen(box: tuple, others=()) -> tuple:
    """[?] 로 다시 읽을 자리: 옆으로 3 PAD · 위 · 아래로 높이 반만큼 — 옆 수식 앞에서 멈춤"""
    h = box[3] - box[1]
    top, bottom = room(box, others)
    return (box[0] - 3 * PAD, min(max(box[1] - h / 2, top), box[1]), box[2] + 3 * PAD, max(min(box[3] + h / 2, bottom), box[3]))


def to_left(box: tuple, left: float | None) -> tuple:
    """= 로 시작한 답을 다시 읽을 자리: 왼쪽으로만 글 칸 끝까지(T32 — 상자가 P_t 를 놓친 꼴 · 위 · 아래 본문 줄은 안 넣음)"""
    return (box[0] - 3 * PAD if left is None else min(box[0] - 3 * PAD, left - PAD), box[1], box[2], box[3])


def column_left(box: tuple, texts: list[tuple]) -> float | None:
    """수식 바로 위 · 아래(수식 높이 두 배 안) 글 중 가로로 겹치는 것의 왼쪽 끝 = 글 칸 왼쪽(없으면 None)"""
    h = box[3] - box[1]
    near = [t[0] for t in texts if min(box[2], t[2]) > max(box[0], t[0])
            and t[1] < box[3] + 2 * h and t[3] > box[1] - 2 * h]
    return min(near, default=None)
