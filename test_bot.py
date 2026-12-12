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
    def send(self, chat_id, text, keyboard=None, reply_to=None):
        return self.call("sendMessage", {"chat_id": chat_id, "text": text, "kb": keyboard,
                                        "reply_to_message_id": reply_to})
    def edit(self, chat_id, message_id, text, keyboard=None):
        return self.call("editMessageText", {"chat_id": chat_id, "message_id": message_id, "text": text, "kb": keyboard})
    def send_document(self, chat_id, file_id, caption, reply_to=None):
        return self.call("sendDocument", {"chat_id": chat_id, "document": file_id, "caption": caption,
                                        "reply_to_message_id": reply_to})

fb = FakeBot()
state = {}
B.handle_update(fb, terms, {"message": {"chat": {"id": 1, "type": "private"}, "text": "/start"}}, state)
B.handle_update(fb, terms, {"callback_query": {"id": "x", "data": "t:4", "message": {"chat": {"id": 1, "type": "private"}, "message_id": 5}}}, state)
B.handle_update(fb, terms, {"callback_query": {"id": "x", "data": "s:4:0", "message": {"chat": {"id": 1, "type": "private"}, "message_id": 5}}}, state)
B.handle_update(fb, terms, {"callback_query": {"id": "x", "data": "p:4:0:1", "message": {"chat": {"id": 1, "type": "private"}, "message_id": 5}}}, state)
B.handle_update(fb, terms, {"message": {"chat": {"id": 1, "type": "private"}, "text": "/search pressure"}}, state)
B.handle_update(fb, terms, {"message": {"chat": {"id": 1, "type": "private"}, "text": "pressure"}}, state)
# ---- الجروبات: بنرد على المنشن والرد على البوت بس
B.ALIASES.update(B.load_aliases())
print("\naliases loaded:", len(B.ALIASES))

fb.id = 777
grp = {"id": -100999, "type": "supergroup"}


def group_update(text, sender=42, is_bot=False, reply_to=None):
    msg = {"message_id": 1, "date": 0, "chat": dict(grp),
           "from": {"id": sender, "is_bot": is_bot}, "text": text}
    if reply_to is not None:
        msg["reply_to_message"] = reply_to
    return {"update_id": 1, "message": msg}


def run(update):
    fb.calls.clear()
    B.handle_update(fb, terms, update, {})
    return list(fb.calls)


def bot_reply():
    return {"message_id": 5, "from": {"id": 777, "is_bot": True}, "text": "..."}


def first_call(update):
    calls = run(update)
    return calls[0] if calls else None


c = first_call(group_update("@MoONurseBot"))
has_help = bool(c) and c[0] == "sendMessage" and "Mo_ohtadi" in c[1]["text"]

c = first_call(group_update("/start@MoONurseBot"))
group_start = bool(c) and c[0] == "sendMessage"

c = first_call(group_update("يا MoO zzzz"))
no_results = bool(c) and c[0] == "sendMessage" and "مفيش" in c[1]["text"]

link_fallback = any(c[0] == "sendMessage" and "t.me/Mo_ohtadi/" in c[1]["text"]
                    for c in run(group_update("يا MoO ضغط")))

cases = [
    ("group message without a mention is ignored", run(group_update("الملفات فين يا جماعة؟")) == []),
    ("another bot's message is ignored", run(group_update("يا MoO اطفال", sender=9, is_bot=True)) == []),
    ("channel message is ignored",
     run({"message": {"chat": {"id": -1007777, "type": "channel"},
                      "from": {"id": 42}, "text": "يا MoO اطفال"}}) == []),
    ("reply to someone else is ignored",
     run(group_update("اطفال", reply_to={"message_id": 4, "from": {"id": 43, "is_bot": False}})) == []),
    ("vocative mention + keyword sends the file",
     any(c[0] == "sendDocument" for c in run(group_update("يا MoO اطفال")))),
    ("@mention + keyword sends the file",
     any(c[0] == "sendDocument" for c in run(group_update("@MoONurseBot اطفال")))),
    ("arabic keyword finds the english file name",
     any(c[0] == "sendDocument" for c in run(group_update("يا MoO التهاب رئوي")))),
    ("reply to the bot gets an answer",
     any(c[0] == "sendDocument" for c in run(group_update("اطفال", reply_to=bot_reply())))),
    ("bare mention gets the help line", has_help),
    ("/start@bot in a group gets the help line", group_start),
    ("/search@bot in a group works",
     any(c[0] == "sendDocument" for c in run(group_update("/search@MoONurseBot اطفال")))),
    ("keyword with no results answers honestly", no_results),
    ("file without file_id falls back to the channel link", link_fallback),
    ("private chat still answers /start",
     any(c[0] == "sendMessage" for c in run({"message": {"chat": {"id": 1, "type": "private"},
                                                        "from": {"id": 42}, "text": "/start"}}))),
]

# ---- النداء باسم تاني: Instinct / انستينكت
c = first_call(group_update("انستنكت"))
trigger_alone = bool(c) and c[0] == "sendMessage"

cases += [
    ("Instinct + keyword sends the file",
     any(c[0] == "sendDocument" for c in run(group_update("Instinct اطفال")))),
    ("انستينكت + keyword sends the file",
     any(c[0] == "sendDocument" for c in run(group_update("انستينكت اطفال")))),
    ("انستنكت alone gets the intro", trigger_alone),
    ("a message with neither name nor mention is ignored",
     run(group_update("الالتهاب الرئوي في المحاضرة الرابعة")) == []),
]

# ---- الرد بيروح كرد على الرسالة نفسها
calls = run(group_update("يا MoO اطفال"))
cases.append(("group replies are sent as a reply to the message",
              bool(calls) and all(c[1].get("reply_to_message_id") == 1 for c in calls)))

# ---- الـ offset: بيتحفظ، ومابيتقدّمش لو الإرسال فشل
import tempfile
_saved_state = (B.STATE_DIR, B.OFFSET_FILE)
B.STATE_DIR = tempfile.mkdtemp()
B.OFFSET_FILE = os.path.join(B.STATE_DIR, "offset.json")
B.save_offset(41)
cases.append(("the offset survives a restart", B.load_offset() == 41))


class FailingBot(FakeBot):
    def __init__(self):
        FakeBot.__init__(self)
        self.fail = True
        self.id = 777

    def call(self, method, params=None, timeout=35):
        if self.fail and method in ("sendMessage", "sendDocument"):
            raise B.ApiError(400, "Bad Request: chat not found")
        return FakeBot.call(self, method, params, timeout)


fb2 = FailingBot()
u = {"update_id": 500, "message": {"message_id": 9, "chat": dict(grp),
                                    "from": {"id": 42, "is_bot": False}, "text": "يا MoO اطفال"}}
cases.append(("a failed send does not advance the offset",
              B.process_updates(fb2, terms, [u], {}, 100, {}) == 100))
fb2.fail = False
cases.append(("a confirmed send advances the offset past the update",
              B.process_updates(fb2, terms, [u], {}, 100, {}) == 501))
cases.append(("the offset is written to disk after the send", B.load_offset() == 501))
B.STATE_DIR, B.OFFSET_FILE = _saved_state
for label, ok in cases:
    print(("  ok   " if ok else "  FAIL ") + label)
    if not ok:
        problems.append("group: " + label)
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

print("\nPROBLEMS:", problems if problems else "none")
