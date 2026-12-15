"""Xotirada saqlanadigan umumiy holatlar (bot qayta ishga tushsa tozalanadi)."""

games = {}  # gid -> o'yin (tosh-qaychi-qog'oz, X-O)
guess = {}  # chat_id -> {"n": yashirin son, "tries": {user_id: urinishlar}}
polls = {}  # poll_id -> {"chat", "correct", "ts"}
pending = {}  # chek yuboruvchi user_id -> guruh id
admin_state = {}  # admin panel holati
known_groups = set()
last_msg = {}  # (chat_id, user_id) -> oxirgi ball olgan vaqt
last_text = {}  # (chat_id, user_id) -> oxirgi xabar matni
last_alert = [0.0]
quiz_last = {}  # chat_id -> oxirgi viktorina vaqti
quiz_bags = {}  # chat_id -> hali berilmagan savollar indekslari


def get_game(gid, kind):
    g = games.get(gid)
    return g if g and g["type"] == kind else None
