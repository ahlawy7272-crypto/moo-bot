#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
MoO — بوت مذكرات الترم.
يشتغل على Telegram Bot API بـ long polling، مكتبة Python القياسية بس.
التوكن بيجي من متغير البيئة TELEGRAM_BOT_TOKEN فقط.
"""
import json
import os
import re
import signal
import sys
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request

API_ROOT = "https://api.telegram.org/bot"
CHANNEL_LINK = "https://t.me/Mo_ohtadi/"

TERM_TITLES = {
    "2": "الترم الثاني",
    "3": "الترم الثالث",
    "4": "الترم الرابع",
    "5": "الترم الخامس",
    "6": "الترم السادس",
}
TERM_ORDER = ["2", "3", "4", "5", "6"]
PAGE_SIZE = 8
MAX_TEXT = 3800
MAX_BUTTON = 60
SEARCH_LIMIT = 8

_stop = False


def _sigterm(signum, frame):
    global _stop
    _stop = True


# ---------------------------------------------------------------- data
def load_data():
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, "data.json"), "r", encoding="utf-8") as fh:
        raw = json.load(fh)
    return raw["terms"]


def file_link(fid):
    return CHANNEL_LINK + str(fid)


def file_icon(kind):
    return {"video": "🎬", "photo": "🖼", "document": "📄", "audio": "🎧"}.get(kind, "📄")


def file_buttons(tid, sidx, fidx, item, num):
    """زرار الملف: لو معانا file_id الزرار بيبعت الملف نفسه، غير كده بيفتح اللينك.
    وفي الحالتين فيه زرار 🔗 جنبه بيفتح الملف على القناة."""
    label = "%s %d. %s" % (file_icon(item["type"]), num, clip(item["name"], 42))
    if item.get("file_id"):
        primary = {"text": label, "callback_data": "f:%s:%d:%d" % (tid, sidx, fidx)}
    else:
        primary = {"text": label, "url": file_link(item["id"])}
    return [primary, {"text": "🔗", "url": file_link(item["id"])}]


def find_file(terms, tid, sidx, fidx):
    term = terms.get(tid) or {}
    subjects = term.get("subjects") or []
    if not 0 <= sidx < len(subjects):
        return None
    files = subjects[sidx]["files"]
    if not 0 <= fidx < len(files):
        return None
    return files[fidx]


def esc(text):
    return (str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def clip(text, limit):
    text = str(text)
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


# ---------------------------------------------------------------- search
_AR_DIACRITICS = re.compile(r"[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed\u0640]")


def normalize(text):
    text = _AR_DIACRITICS.sub("", str(text)).lower()
    for src, dst in (("أ", "ا"), ("إ", "ا"), ("آ", "ا"), ("ى", "ي"), ("ئ", "ي"),
                     ("ؤ", "و"), ("ة", "ه"), ("_", " "), ("-", " ")):
        text = text.replace(src, dst)
    return re.sub(r"\s+", " ", text).strip()


def search_terms(terms, query):
    needle = normalize(query)
    if not needle:
        return []
    words = [w for w in needle.split(" ") if len(w) > 1] or [needle]
    hits = []
    for tid in TERM_ORDER:
        term = terms.get(tid)
        if not term or term.get("coming_soon"):
            continue
        for sidx, subject in enumerate(term["subjects"]):
            subj_norm = normalize(subject["name"])
            for fidx, item in enumerate(subject["files"]):
                hay = subj_norm + " " + normalize(item["name"])
                if all(w in hay for w in words):
                    hits.append((tid, sidx, fidx, subject["name"], item))
                    if len(hits) >= SEARCH_LIMIT * 4:
                        return hits
    return hits


# ---------------------------------------------------------------- telegram api
class Bot:
    def __init__(self, token):
        self.token = token
        self.base = API_ROOT + token + "/"
        self.username = ""

    def call(self, method, params=None, timeout=35):
        data = None
        url = self.base + method
        if params is not None:
            data = json.dumps(params).encode("utf-8")
        req = urllib.request.Request(url, data=data)
        if data is not None:
            req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", "replace")
            try:
                payload = json.loads(body)
            except Exception:
                payload = {"ok": False, "error_code": exc.code,
                           "description": body[:300]}
        if payload.get("ok"):
            return payload.get("result")
        err = payload.get("description", "")
        code = payload.get("error_code")
        raise ApiError(code, err, payload)

    # -- convenience
    def send(self, chat_id, text, keyboard=None):
        params = {
            "chat_id": chat_id,
            "text": text,
            "parse_mode": "HTML",
            "link_preview_options": {"is_disabled": True},
        }
        if keyboard is not None:
            params["reply_markup"] = {"inline_keyboard": keyboard}
        return self.call("sendMessage", params)

    def send_document(self, chat_id, file_id, caption):
        params = {
            "chat_id": chat_id,
            "document": file_id,
            "caption": clip(caption, 1024),
        }
        return self.call("sendDocument", params, timeout=60)

    def edit(self, chat_id, message_id, text, keyboard=None):
        params = {
            "chat_id": chat_id,
            "message_id": message_id,
            "text": text,
            "parse_mode": "HTML",
            "link_preview_options": {"is_disabled": True},
        }
        if keyboard is not None:
            params["reply_markup"] = {"inline_keyboard": keyboard}
        return self.call("editMessageText", params)


class ApiError(Exception):
    def __init__(self, code, description, payload=None):
        super().__init__("%s %s" % (code, description))
        self.code = code
        self.description = description or ""
        self.payload = payload or {}


# ---------------------------------------------------------------- views
def view_home(terms):
    text = ("أهلاً يا دكتور 👋\n"
            "دي كل مذكرات الكلية مرتبة بالترم والمادة.\n\n"
            "اختار الترم:")
    rows, row = [], []
    for tid in TERM_ORDER:
        term = terms.get(tid) or {}
        title = TERM_TITLES.get(tid, "الترم " + tid)
        if term.get("coming_soon"):
            title += " (قريبًا)"
        row.append({"text": title, "callback_data": "t:" + tid})
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([{"text": "🔍 بحث في الملفات", "callback_data": "search"}])
    return text, rows


def view_term(terms, tid):
    term = terms.get(tid)
    title = TERM_TITLES.get(tid, "الترم " + tid)
    if not term:
        return ("معلش، الترم ده مش موجود.",
                [[{"text": "🔙 رجوع", "callback_data": "home"}]])
    if term.get("coming_soon"):
        text = ("⏳ <b>%s</b>\n"
                "الملفات لسه مش مرفوعة على القناة.\n"
                "هنضيفها هنا أول ما تنزل إن شاء الله." % title)
        return text, [[{"text": "🔙 رجوع", "callback_data": "home"}]]

    total = sum(len(s["files"]) for s in term["subjects"])
    text = ("📘 <b>%s</b>\n"
            "%d مادة · %d ملف\n\n"
            "اختار المادة:" % (title, len(term["subjects"]), total))
    rows = []
    for idx, subject in enumerate(term["subjects"]):
        label = "%s (%d)" % (clip(subject["name"], 44), len(subject["files"]))
        rows.append([{"text": label, "callback_data": "s:%s:%d" % (tid, idx)}])
    rows.append([{"text": "🔙 رجوع للترمات", "callback_data": "home"}])
    return text, rows


def view_subject(terms, tid, sidx, page):
    term = terms.get(tid) or {}
    subjects = term.get("subjects") or []
    if sidx >= len(subjects):
        return ("معلش، المادة دي مش موجودة.",
                [[{"text": "🔙 رجوع", "callback_data": "t:" + tid}]])
    subject = subjects[sidx]
    files = subject["files"]
    pages = max(1, (len(files) + PAGE_SIZE - 1) // PAGE_SIZE)
    page = max(0, min(page, pages - 1))
    chunk = files[page * PAGE_SIZE:(page + 1) * PAGE_SIZE]

    lines = ["📗 <b>%s</b>" % esc(subject["name"]),
             "%s · %d ملف · صفحة %d/%d" % (TERM_TITLES.get(tid, ""), len(files), page + 1, pages),
             ""]
    rows = []
    for offset, item in enumerate(chunk):
        num = page * PAGE_SIZE + offset + 1
        lines.append("%d. %s <b>%s</b> — %s" % (
            num, file_icon(item["type"]), esc(item["name"]), item["size"]))
        rows.append(file_buttons(tid, sidx, page * PAGE_SIZE + offset, item, num))
    text = "\n".join(lines)
    if len(text) > MAX_TEXT:
        text = text[:MAX_TEXT] + "\n…"

    if pages > 1:
        nav = []
        nav.append({"text": "◀️ السابق", "callback_data": "p:%s:%d:%d" % (tid, sidx, page - 1)}
                   if page > 0 else {"text": "◀️", "callback_data": "noop"})
        nav.append({"text": "%d/%d" % (page + 1, pages), "callback_data": "noop"})
        nav.append({"text": "التالي ▶️", "callback_data": "p:%s:%d:%d" % (tid, sidx, page + 1)}
                   if page < pages - 1 else {"text": "▶️", "callback_data": "noop"})
        rows.append(nav)
    rows.append([{"text": "🔙 رجوع للمواد", "callback_data": "t:" + tid}])
    return text, rows


def view_search_hint():
    return ("🔍 اكتب كلمة من اسم الملف أو المادة.\n"
            "مثال: <code>pressure</code> أو <code>اطفال</code>",
            [[{"text": "🔙 رجوع", "callback_data": "home"}]])


def view_search(terms, query):
    hits = search_terms(terms, query)
    if not hits:
        return ("مفيش نتائج لـ «%s».\nجرّب كلمة تانية." % esc(query),
                [[{"text": "🔙 رجوع", "callback_data": "home"}]])
    hits = hits[:SEARCH_LIMIT]
    lines = ["🔍 <b>نتائج البحث:</b> «%s»" % esc(query), ""]
    rows = []
    for num, (tid, sidx, fidx, sname, item) in enumerate(hits, 1):
        lines.append("%d. %s <b>%s</b> — %s" % (num, file_icon(item["type"]), esc(item["name"]), item["size"]))
        lines.append("%s · %s" % (TERM_TITLES.get(tid, tid), esc(sname)))
        rows.append(file_buttons(tid, sidx, fidx, item, num))
    text = "\n".join(lines)
    if len(text) > MAX_TEXT:
        text = text[:MAX_TEXT] + "\n…"
    rows.append([{"text": "🔙 رجوع", "callback_data": "home"}])
    return text, rows


def deliver_file(bot, terms, chat_id, data):
    """بيبعت الملف نفسه لو معانا file_id، وإلا بيرجع للينك."""
    parts = data.split(":")
    if len(parts) != 4:
        return
    _, tid, sidx, fidx = parts
    item = find_file(terms, tid, int(sidx), int(fidx))
    if item is None:
        bot.send(chat_id, "معلش، الملف ده مش موجود.",
                 [[{"text": "🏠 القائمة", "callback_data": "home"}]])
        return
    file_id = item.get("file_id")
    if file_id:
        try:
            bot.send_document(chat_id, file_id, item["name"])
            return
        except ApiError as exc:
            # file_id بايظ؟ منسيبش الدكتور من غير حاجة: بنبعت اللينك بدله.
            print("sendDocument failed for id %s: %s" % (item["id"], exc), flush=True)
    bot.send(chat_id,
             "📄 <b>%s</b>\n%s\n\n%s" % (esc(item["name"]), esc(item["size"]),
                                          file_link(item["id"])),
             [[{"text": "🏠 القائمة", "callback_data": "home"}]])


# ---------------------------------------------------------------- updates
def is_private(message):
    chat = message.get("chat") or {}
    return chat.get("type") == "private"


def handle_update(bot, terms, update, state):
    if "callback_query" in update:
        cb = update["callback_query"]
        data = cb.get("data") or ""
        message = cb.get("message") or {}
        chat = message.get("chat") or {}
        if chat.get("type") != "private":
            bot.call("answerCallbackQuery", {"callback_query_id": cb["id"]})
            return
        chat_id = chat["id"]
        message_id = message.get("message_id")
        try:
            if data == "noop":
                bot.call("answerCallbackQuery", {"callback_query_id": cb["id"]})
                return
            if data.startswith("f:"):
                bot.call("answerCallbackQuery", {"callback_query_id": cb["id"]})
                deliver_file(bot, terms, chat_id, data)
                return
            if data == "home":
                text, kb = view_home(terms)
            elif data == "search":
                text, kb = view_search_hint()
                state[chat_id] = "search"
            elif data.startswith("t:"):
                text, kb = view_term(terms, data[2:])
            elif data.startswith("s:"):
                _, tid, sidx = data.split(":")
                text, kb = view_subject(terms, tid, int(sidx), 0)
            elif data.startswith("p:"):
                _, tid, sidx, page = data.split(":")
                text, kb = view_subject(terms, tid, int(sidx), int(page))
            else:
                text, kb = view_home(terms)
            bot.call("answerCallbackQuery", {"callback_query_id": cb["id"]})
            try:
                bot.edit(chat_id, message_id, text, kb)
            except ApiError as exc:
                if "not modified" not in exc.description:
                    raise
        except ApiError as exc:
            print("callback error: %s" % exc, flush=True)
            try:
                bot.call("answerCallbackQuery", {"callback_query_id": cb["id"],
                                                 "text": "حصل خطأ بسيط، جرّب تاني."})
            except Exception:
                pass
        return

    message = update.get("message")
    if not message or not is_private(message):
        return
    chat_id = message["chat"]["id"]
    text = (message.get("text") or "").strip()
    if not text:
        return
    if text.startswith("/"):
        command = text.split()[0].split("@")[0].lower()
        args = text[len(text.split()[0]):].strip()
        if command in ("/start", "/menu", "/terms"):
            body, kb = view_home(terms)
            bot.send(chat_id, body, kb)
        elif command == "/help":
            bot.send(chat_id,
                     "البوت بيعرض مذكرات الترمات من قناة @Mo_ohtadi.\n\n"
                     "/start — القائمة الرئيسية\n"
                     "/search كلمة — بحث في أسماء الملفات والمواد\n\n"
                     "بيشتغل في الشات الخاص بس.",
                     [[{"text": "🏠 القائمة", "callback_data": "home"}]])
        elif command == "/search":
            if args:
                body, kb = view_search(terms, args)
            else:
                body, kb = view_search_hint()
                state[chat_id] = "search"
            bot.send(chat_id, body, kb)
        else:
            bot.send(chat_id, "مش فاهم الأمر ده. اكتب /start",
                     [[{"text": "🏠 القائمة", "callback_data": "home"}]])
        return

    if state.get(chat_id) == "search":
        body, kb = view_search(terms, text)
        state.pop(chat_id, None)
    else:
        body, kb = view_search(terms, text)
    bot.send(chat_id, body, kb)


def poll_forever(bot, terms, deadline):
    state = {}
    offset = None
    if not bot.username:
        me = bot.call("getMe")
        bot.username = me.get("username", "")
        print("bot @%s (id %s) starting" % (bot.username, me.get("id")), flush=True)
    try:
        bot.call("deleteWebhook", {"drop_pending_updates": False})
    except ApiError as exc:
        print("deleteWebhook: %s" % exc, flush=True)
    try:
        bot.call("setMyCommands", {"commands": [
            {"command": "start", "description": "القائمة الرئيسية"},
            {"command": "search", "description": "بحث في الملفات"},
            {"command": "help", "description": "مساعدة"},
        ]})
    except ApiError as exc:
        print("setMyCommands: %s" % exc, flush=True)

    # الإقلاع: بنرد على اللي اتبعت والبوت واقف (آخر 6 ساعات) بدل ما نرميه،
    # وبنعدّي أي حاجة أقدم من كده عشان مانبعتش رسايل قديمة.
    offset = 0
    try:
        pending = bot.call("getUpdates", {"offset": 0, "timeout": 0, "limit": 50,
                                          "allowed_updates": ["message", "callback_query"]}) or []
    except ApiError as exc:
        print("priming getUpdates: %s" % exc, flush=True)
        pending = []
    if pending:
        cutoff = time.time() - 6 * 3600
        answered = 0
        for update in pending:
            offset = update["update_id"] + 1
            stamp = (update.get("message") or {}).get("date") or \
                    ((update.get("callback_query") or {}).get("message") or {}).get("date") or 0
            if stamp and stamp < cutoff:
                continue
            try:
                handle_update(bot, terms, update, state)
                answered += 1
            except Exception:
                print("backlog handler crash:\n%s" % traceback.format_exc(), flush=True)
        print("answered %d message(s) sent while the bot was down" % answered, flush=True)

    idle_since = time.time()
    while not _stop:
        if time.time() > deadline:
            print("max runtime reached, exiting cleanly", flush=True)
            return
        try:
            updates = bot.call("getUpdates",
                               {"offset": offset, "timeout": 25,
                                "allowed_updates": ["message", "callback_query"]},
                               timeout=40) or []
        except ApiError as exc:
            if exc.code == 409:
                print("409 conflict, another poller is running; backing off", flush=True)
                time.sleep(5)
                continue
            print("getUpdates error: %s" % exc, flush=True)
            time.sleep(3)
            continue
        except Exception as exc:  # network blip
            print("network error: %s: %s" % (type(exc).__name__, exc), flush=True)
            time.sleep(3)
            continue
        for update in updates:
            offset = max(offset or 0, update["update_id"] + 1)
            try:
                handle_update(bot, terms, update, state)
            except ApiError as exc:
                print("handler api error: %s" % exc, flush=True)
            except Exception:
                print("handler crash:\n%s" % traceback.format_exc(), flush=True)
        if updates:
            idle_since = time.time()
        elif time.time() - idle_since > 300:
            print("alive, polling, no new updates", flush=True)
            idle_since = time.time()
    print("stop requested, exiting", flush=True)


def main():
    signal.signal(signal.SIGTERM, _sigterm)
    signal.signal(signal.SIGINT, _sigterm)

    max_runtime = 19800
    for i, arg in enumerate(sys.argv):
        if arg == "--max-runtime" and i + 1 < len(sys.argv):
            max_runtime = int(sys.argv[i + 1])

    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        print("TELEGRAM_BOT_TOKEN is not set", flush=True)
        return 2
    terms = load_data()
    total = sum(len(s["files"]) for t in terms.values() for s in t.get("subjects", []))
    print("loaded %d terms, %d files" % (len(terms), total), flush=True)

    deadline = time.time() + max_runtime
    bot = Bot(token)
    restarts = 0
    while not _stop and time.time() < deadline:
        try:
            poll_forever(bot, terms, deadline)
        except Exception:
            restarts += 1
            print("poller crashed (restart %d):\n%s" % (restarts, traceback.format_exc()), flush=True)
            if restarts > 50:
                return 1
            time.sleep(min(60, 5 * restarts))
        else:
            if not _stop and time.time() < deadline:
                print("poller returned early; restarting in 3s", flush=True)
                time.sleep(3)
    return 0


if __name__ == "__main__":
    sys.exit(main())
