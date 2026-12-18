# -*- coding: utf-8 -*-
"""اختبار قسم الألماني من غير شبكة: الشاشات وكل زرار وكل نسخة ملف."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bot as B

terms = B.load_data()
B.GERMAN.update(B.load_german())
B.SEND_PAUSE = 0
problems = []


def check(label, text, kb):
    if len(text) > 4096:
        problems.append("%s: text too long %d" % (label, len(text)))
    for row in kb or []:
        for btn in row:
            if len(btn.get("text", "")) > 64:
                problems.append("%s: button too long %r" % (label, btn["text"]))
            cd = btn.get("callback_data")
            if cd and len(cd.encode()) > 64:
                problems.append("%s: callback_data too long %r" % (label, cd))
            if not cd and not btn.get("url"):
                problems.append("%s: button with no action %r" % (label, btn))


class FakeBot:
    def __init__(self):
        self.sent = []
        self.copied = []
        self.answered = []

    def send(self, chat_id, text, keyboard=None, reply_to=None):
        self.sent.append((text, keyboard))

    def copy(self, chat_id, from_chat_id, message_id):
        self.copied.append((from_chat_id, message_id))

    def call(self, method, params=None, timeout=35):
        if method == "answerCallbackQuery":
            self.answered.append(params)
        return {}

    def edit(self, chat_id, message_id, text, keyboard=None):
        self.sent.append((text, keyboard))


text, kb = B.view_main(terms)
check("main", text, kb)
labels = [btn["text"] for row in kb for btn in row]
assert any("التمريض" in l for l in labels), labels
assert any("الألماني" in l for l in labels), labels
print("=== MAIN ===\n" + text)
print("buttons:", labels)

t_nurse, kb_nurse = B.view_home(terms)
check("nurse", t_nurse, kb_nurse)
assert [r[0]["callback_data"] for r in kb_nurse][0].startswith("t:"), kb_nurse[0]

text, kb = B.view_de_levels()
check("levels", text, kb)
print("\n=== LEVELS ===\n" + text)
print("buttons:", [[b["text"] for b in r] for r in kb])

for level in B.GERMAN["levels_order"]:
    t_l, kb_l = B.view_de_lessons(level)
    check("lessons " + level, t_l, kb_l)
    assert len(kb_l) == 13, (level, len(kb_l))
    for lesson in B.GERMAN["levels"][level]["lessons"]:
        t, kb = B.view_de_lesson(level, lesson["n"])
        check("lesson %s/%d" % (level, lesson["n"]), t, kb)
        for row in kb:
            for btn in row:
                cd = btn.get("callback_data") or ""
                if cd.startswith("dg:"):
                    _, lv, num, kind = cd.split(":")
                    assert lv == level and int(num) == lesson["n"], cd
                    assert kind in ("kb", "ab", "g", "ge", "ka", "aa"), cd

for level in B.GERMAN["levels_order"]:
    data = B.GERMAN["levels"][level]
    for lesson in data["lessons"]:
        for kind in ("kb", "ab", "g", "ge", "ka", "aa"):
            bot = FakeBot()
            B.deliver_german(bot, 1, level, lesson["n"], kind)
            if kind in ("kb", "ab"):
                mid = data.get(kind)
                if mid:
                    assert bot.copied == [(B.GERMAN["group_id"], mid)], (level, lesson["n"], kind, bot.copied)
                else:
                    problems.append("%s/%d: %s has no message id" % (level, lesson["n"], kind))
            if kind in ("g", "ge"):
                mid = data.get("glossar_ar" if kind == "g" else "glossar_en")
                if mid:
                    assert bot.copied == [(B.GERMAN["group_id"], mid)], (level, lesson["n"], kind, bot.copied)
            if kind in ("ka", "aa"):
                ids = lesson["kb_audio" if kind == "ka" else "ab_audio"]
                assert [m for _, m in bot.copied] == ids, (level, lesson["n"], kind)
                if ids:
                    assert bot.sent, (level, lesson["n"], kind)

ids = set()
for level, data in B.GERMAN["levels"].items():
    for key in ("kb", "ab", "glossar_ar", "glossar_en"):
        if data.get(key):
            ids.add(data[key])
    for lesson in data["lessons"]:
        ids.update(lesson["kb_audio"])
        ids.update(lesson["ab_audio"])
bad = [i for i in ids if not (1 <= i <= 600)]
if bad:
    problems.append("message ids out of range: %s" % bad)
print("\nmessage ids used:", len(ids), "range", min(ids), "-", max(ids))

bot = FakeBot()
B.handle_update(bot, terms, {"callback_query": {"id": "1", "data": "de",
                                               "message": {"chat": {"id": 1, "type": "private"},
                                                           "message_id": 5}}}, {})
assert bot.sent and "كورس الألماني" in bot.sent[-1][0], bot.sent

bot = FakeBot()
B.handle_update(bot, terms, {"callback_query": {"id": "2", "data": "dg:A1:1:kb",
                                               "message": {"chat": {"id": 1, "type": "private"},
                                                           "message_id": 5}}}, {})
assert bot.copied == [(B.GERMAN["group_id"], 3)], bot.copied
assert bot.answered, "callback not answered"

bot = FakeBot()
B.handle_update(bot, terms, {"callback_query": {"id": "3", "data": "dg:A2:7:ka",
                                               "message": {"chat": {"id": 1, "type": "private"},
                                                           "message_id": 5}}}, {})
assert not bot.copied and bot.sent, bot.sent
assert "مش مرفوعة" in bot.sent[-1][0], bot.sent[-1][0]

# ---- كل زرار في كل شاشة لازم يتنفّذ من غير أخطاء
def screens():
    yield B.view_main(terms)
    yield B.view_home(terms)
    yield B.view_de_levels()
    for level in B.GERMAN["levels_order"]:
        yield B.view_de_lessons(level)
        for lesson in B.GERMAN["levels"][level]["lessons"]:
            yield B.view_de_lesson(level, lesson["n"])

seen = set()
for text, kb in screens():
    for row in kb or []:
        for btn in row:
            cd = btn.get("callback_data")
            if not cd or cd in seen:
                continue
            seen.add(cd)
            b = FakeBot()
            B.handle_update(b, terms, {"callback_query": {"id": "x", "data": cd,
                                                         "message": {"chat": {"id": 1, "type": "private"},
                                                                     "message_id": 5}}}, {})
            if not b.answered:
                problems.append("callback %r was not answered" % cd)
            for ans in b.answered:
                if ans.get("text") == "حصل خطأ بسيط، جرّب تاني.":
                    problems.append("callback %r crashed" % cd)
            if cd.startswith("dg:") and not b.copied and not b.sent:
                problems.append("callback %r sent nothing" % cd)
print("callbacks exercised:", len(seen))

print("\nPROBLEMS:", problems or "none")
sys.exit(1 if problems else 0)
