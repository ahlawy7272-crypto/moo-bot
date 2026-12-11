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

# ---- كل زرار ملف لازم يفتح الملف الصح، وكل ملف معاه file_id لازم يبقى زرار إرسال
sent, links, doc_buttons = 0, 0, 0
for tid in B.TERM_ORDER:
    for sidx, subject in enumerate(terms[tid]["subjects"]):
        files = subject["files"]
        pages = max(1, (len(files) + B.PAGE_SIZE - 1) // B.PAGE_SIZE)
        for page in range(pages):
            t5, k5 = B.view_subject(terms, tid, sidx, page)
            chunk = files[page * B.PAGE_SIZE:(page + 1) * B.PAGE_SIZE]
            for num, row in enumerate(k5[:len(chunk)]):
                if len(row) != 2 or row[1].get("text") != "\U0001f517":
                    problems.append("subject %s/%d/%d: row %d is not [file][link]" % (tid, sidx, page, num))
                    continue
                links += 1
                if row[0].get("callback_data", "").startswith("f:"):
                    doc_buttons += 1
                    _, t_, s_, f_ = row[0]["callback_data"].split(":")
                    item = B.find_file(terms, t_, int(s_), int(f_))
                    if item is None:
                        problems.append("subject %s/%d/%d: f: button does not resolve" % (tid, sidx, page))
                        continue
                    if not item.get("file_id"):
                        problems.append("subject %s/%d/%d: f: button on a file with no file_id" % (tid, sidx, page))
                    if row[1]["url"] != B.file_link(item["id"]):
                        problems.append("subject %s/%d/%d: link button points elsewhere" % (tid, sidx, page))
                elif not row[0].get("url"):
                    problems.append("subject %s/%d/%d: file button has no action" % (tid, sidx, page))
print("\nsubject buttons: %d send-document, %d link buttons" % (doc_buttons, links))

# البحث: نفس الحاجة
hits = B.search_terms(terms, "pressure")
for tid, sidx, fidx, sname, item in hits:
    got = B.find_file(terms, tid, sidx, fidx)
    if got is not item:
        problems.append("search hit does not resolve: %r" % (item["name"],))
print("search hits resolve:", len(hits))

# الملفات اللي معهاش file_id لازم تفضل لينك
no_fid = [f for tid in B.TERM_ORDER for s in terms[tid]["subjects"] for f in s["files"] if not f.get("file_id")]
print("link-only files:", len(no_fid), "(videos %d)" % sum(1 for f in no_fid if f["type"] == "video"))
print("link-only names over 1024 chars (caption clipped):",
      sum(1 for f in no_fid if len(str(f["name"])) > 1024))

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
    def send_document(self, chat_id, file_id, caption):
        return self.call("sendDocument", {"chat_id": chat_id, "document": file_id, "caption": caption})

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
# ضغط زرار ملف: لازم يبعت الدوكيومنت نفسه بالـ file_id الصح
tid = "4"
sidx = 0
item = terms[tid]["subjects"][sidx]["files"][0]
if item.get("file_id"):
    fb.calls.clear()
    B.handle_update(fb, terms, {"callback_query": {"id": "y", "data": "f:%s:%d:0" % (tid, sidx),
        "message": {"chat": {"id": 1, "type": "private"}, "message_id": 5}}}, state)
    docs = [c for c in fb.calls if c[0] == "sendDocument"]
    if not docs:
        problems.append("tapping a file button did not call sendDocument")
    elif docs[0][1]["document"] != item["file_id"]:
        problems.append("sendDocument used the wrong file_id")
    elif docs[0][1]["caption"] != item["name"]:
        problems.append("sendDocument caption is not the filename")
    elif not any(c[0] == "answerCallbackQuery" for c in fb.calls):
        problems.append("callback was never answered")

# ملف من غير file_id: لازم يبعت اللينك
link_only = next(f for tid2 in B.TERM_ORDER for s in terms[tid2]["subjects"] for f in s["files"] if not f.get("file_id"))
idx = next(i for i, f in enumerate(terms["3"]["subjects"][0]["files"]) if f is link_only) if any(f is link_only for f in terms["3"]["subjects"][0]["files"]) else None
found = None
for tid2 in B.TERM_ORDER:
    for s2i, s in enumerate(terms[tid2]["subjects"]):
        for f2i, f in enumerate(s["files"]):
            if not f.get("file_id"):
                found = (tid2, s2i, f2i, f)
                break
        if found: break
    if found: break
fb.calls.clear()
B.handle_update(fb, terms, {"callback_query": {"id": "z", "data": "f:%s:%d:%d" % found[:3],
    "message": {"chat": {"id": 1, "type": "private"}, "message_id": 5}}}, state)
if any(c[0] == "sendDocument" for c in fb.calls):
    problems.append("a file without file_id tried to send a document")
msgs = [c for c in fb.calls if c[0] == "sendMessage"]
if not msgs or B.file_link(found[3]["id"]) not in msgs[0][1]["text"]:
    problems.append("link-only file did not fall back to the channel link")

print("\ncallbacks exercised:", [c[0] for c in fb.calls])
print("group/channel ignored: ok")

print("\nPROBLEMS:", problems if problems else "none")
