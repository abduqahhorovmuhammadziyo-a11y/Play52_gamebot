# -*- coding: utf-8 -*-
"""X-O taxtasi uchun umumiy mantiq (bot ham, Mini App ham bir xil qoidalarda o'ynaydi).

Bu modul aiogramni import qilmaydi. `handlers/xo.py` dagi eski funksiyalar shu yerga
ko'chirildi, shuning uchun ikkala interfeysda ham yutish qoidalari bir xil.
"""
import random

LINES = ((0, 1, 2), (3, 4, 5), (6, 7, 8), (0, 3, 6), (1, 4, 7), (2, 5, 8), (0, 4, 8), (2, 4, 6))


def winner(board):
    """0 — ❌ yutdi, 1 — ⭕ yutdi, None — hali tugamagan."""
    for a, b, c in LINES:
        if board[a] is not None and board[a] == board[b] == board[c]:
            return board[a]
    return None


def full(board):
    return all(c is not None for c in board)


def score(board, player, depth=0):
    """Minimaks bahosi: bot (1) uchun musbat, odam (0) uchun manfiy."""
    w = winner(board)
    if w == 1:
        return 10 - depth
    if w == 0:
        return depth - 10
    if full(board):
        return 0
    scores = []
    for i, c in enumerate(board):
        if c is None:
            board[i] = player
            scores.append(score(board, 1 - player, depth + 1))
            board[i] = None
    return max(scores) if player == 1 else min(scores)


def bot_cell(board):
    """Bot uchun eng yaxshi katak (yutish, to'sish yoki markaz)."""
    best, cells = -99, []
    for i, c in enumerate(board):
        if c is None:
            board[i] = 1
            s = score(board, 0, 1)
            board[i] = None
            if s > best:
                best, cells = s, [i]
            elif s == best:
                cells.append(i)
    if not cells:
        return None
    # markaz va burchaklarni biroz afzal ko'ramiz (o'yin qiziqarli bo'lsin)
    for prefer in (4, 0, 2, 6, 8):
        if prefer in cells:
            return prefer
    return random.choice(cells)
