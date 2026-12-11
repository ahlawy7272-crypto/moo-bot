# -*- coding: utf-8 -*-
"""اختبار محلي سريع للشاشات من غير شبكة."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bot as B

terms = B.load_data()
problems = []


def check(label, text, kb):
    if len(text) > 4096:
        problems.append("%s: text too long %d" % (label, len(text)))
    if kb is not None:
        if len(kb) > 100:
            problems.append("%s: too many rows %d" % (label, len(kb)))
        for row in kb:
            for btn in row:
                if len(btn.get("text", "")) > 64:
                    problems.append("%s: button text too long %r" % (label, btn["text"]))
                cd = btn.get("callback_data")
                if cd and len(cd.encode()) > 64:
                    problems.append("%s: callback_data too long %r" % (label, cd))
                if not cd and not btn.get("url"):
                    problems.append("%s: button with no action %r" % (label, btn))


text, kb = B.view_home(terms)
check("home", text, kb)
print("=== HOME ===\n" + text)
print("rows:", [r[0]["text"] for r in kb])

for tid in B.TERM_ORDER:
    text, kb = B.view_term(terms, tid)
    check("term " + tid, text, kb)
    print("\n=== TERM %s ===\n%s" % (tid, text))
    term = terms[tid]
    for sidx, subject in enumerate(term["subjects"]):
        pages = max(1, (len(subject["files"]) + B.PAGE_SIZE - 1) // B.PAGE_SIZE)
        for page in range(pages):
            t2, k2 = B.view_subject(terms, tid, sidx, page)
            check("subject %s/%d/%d" % (tid, sidx, page), t2, k2)
    if term["subjects"]:
        t2, k2 = B.view_subject(terms, tid, 0, 0)
        print("--- first subject of term %s ---\n%s" % (tid, t2[:700]))

for q in ["pressure", "اطفال", "NGT", "فديو", "حالات حرجة", "zzzzz"]:
    t3, k3 = B.view_search(terms, q)
    check("search " + q, t3, k3)
    print("\n=== SEARCH %r === %d chars, %d buttons" % (q, len(t3), sum(len(r) for r in k3)))

t4, k4 = B.view_search_hint()
check("hint", t4, k4)

# simulate a full callback walk
class FakeBot:
    def __init__(self):
        self.calls = []
        self.username = "MoONurseBot"
    def call(self, method, params=None, timeout=35):
        self.calls.append((method, params))
        return True
    def send(self, chat_id, text, keyboard=None):
        return self.call("sendMessage", {"chat_id": chat_id, "text": text, "kb": keyboard})
    def edit(self, chat_id, message_id, text, keyboard=None):
        return self.call("editMessageText", {"chat_id": chat_id, "message_id": message_id, "text": text, "kb": keyboard})

fb = FakeBot()
state = {}
B.handle_update(fb, terms, {"message": {"chat": {"id": 1, "type": "private"}, "text": "/start"}}, state)
B.handle_update(fb, terms, {"callback_query": {"id": "x", "data": "t:4", "message": {"chat": {"id": 1, "type": "private"}, "message_id": 5}}}, state)
B.handle_update(fb, terms, {"callback_query": {"id": "x", "data": "s:4:0", "message": {"chat": {"id": 1, "type": "private"}, "message_id": 5}}}, state)
B.handle_update(fb, terms, {"callback_query": {"id": "x", "data": "p:4:0:1", "message": {"chat": {"id": 1, "type": "private"}, "message_id": 5}}}, state)
B.handle_update(fb, terms, {"message": {"chat": {"id": 1, "type": "private"}, "text": "/search pressure"}}, state)
B.handle_update(fb, terms, {"message": {"chat": {"id": 1, "type": "private"}, "text": "pressure"}}, state)
# group chat must be ignored
before = len(fb.calls)
B.handle_update(fb, terms, {"message": {"chat": {"id": -100, "type": "group"}, "text": "/start"}}, state)
B.handle_update(fb, terms, {"message": {"chat": {"id": -100, "type": "channel"}, "text": "/start"}}, state)
assert len(fb.calls) == before, "group/channel message was answered"
print("\ncallbacks exercised:", [c[0] for c in fb.calls])
print("group/channel ignored: ok")

print("\nPROBLEMS:", problems if problems else "none")
