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
import subprocess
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
GROUP_RESULTS = 3
ALIASES = {}
GERMAN = {}
SLICES = {}
MENSCHEN_AUDIO = {}
MENSCHEN_LESSONS = {}
MENSCHEN_LEVELS = {}
MENSCHEN_ROADMAP = {}
VIDEOS = {}
QUIZ = {}
OFFSET_COMMIT_EVERY = 1200
# فاصل صغير بين تراكات الصوت عشان تليجرام ما يزعلش
SEND_PAUSE = 0.45

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATE_DIR = os.path.join(BASE_DIR, "state")
OFFSET_FILE = os.path.join(STATE_DIR, "offset.json")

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


def load_aliases():
    """مرادفات إنجليزي لكلمات عربي (data/aliases.json) — اختياري."""
    here = os.path.dirname(os.path.abspath(__file__))
    try:
        with open(os.path.join(here, "data", "aliases.json"), "r", encoding="utf-8") as fh:
            raw = json.load(fh)
    except (OSError, ValueError):
        return {}
    return {normalize(k): v for k, v in raw.items() if v}


def load_json_data(name):
    here = os.path.dirname(os.path.abspath(__file__))
    try:
        with open(os.path.join(here, "data", name), "r", encoding="utf-8") as fh:
            raw = json.load(fh)
    except (OSError, ValueError):
        return {}
    return raw if isinstance(raw, dict) else {}


def load_german():
    """قسم كورس الألماني (data/german.json) — من غير ما يوقف البوت لو الملف ناقص."""
    here = os.path.dirname(os.path.abspath(__file__))
    try:
        with open(os.path.join(here, "data", "german.json"), "r", encoding="utf-8") as fh:
            raw = json.load(fh)
    except (OSError, ValueError):
        return {}
    return raw if isinstance(raw, dict) else {}


# ---------------------------------------------------------------- offset
def load_offset():
    """الـ offset المحفوظ من التشغيل اللي فات، أو 0 لو مفيش."""
    try:
        with open(OFFSET_FILE, "r", encoding="utf-8") as fh:
            return int(json.load(fh).get("offset") or 0)
    except (OSError, ValueError, TypeError, AttributeError):
        return 0


def save_offset(offset):
    try:
        os.makedirs(STATE_DIR, exist_ok=True)
        tmp = OFFSET_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump({"offset": int(offset),
                       "saved_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}, fh)
        os.replace(tmp, OFFSET_FILE)
    except OSError as exc:
        print("could not save offset: %s" % exc, flush=True)


def commit_offset(reason=""):
    """بيسجّل الـ offset في الريبو، عشان الجوب اللي بعده يكمّل من نفس المكان.
    لو الـ push فشل، البوت بيكمّل شغل عادي — الـ offset المحلي يفضل صح."""
    try:
        subprocess.run(["git", "add", "state/offset.json"], cwd=BASE_DIR,
                       capture_output=True, check=False)
        if subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=BASE_DIR,
                          capture_output=True, check=False).returncode == 0:
            return False
        message = "state: polling offset %d%s" % (load_offset(), (" " + reason) if reason else "")
        subprocess.run(["git", "-c", "user.name=MoO bot",
                        "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com",
                        "commit", "-q", "-m", message], cwd=BASE_DIR,
                       capture_output=True, check=False)
        subprocess.run(["git", "pull", "--rebase", "--quiet"], cwd=BASE_DIR,
                       capture_output=True, check=False)
        push = subprocess.run(["git", "push", "-q"], cwd=BASE_DIR,
                              capture_output=True, check=False)
        if push.returncode != 0:
            print("offset commit push failed: %s" % push.stderr.decode("utf-8", "replace")[:200], flush=True)
            return False
        print("saved offset to the repo (%s)" % reason, flush=True)
        return True
    except Exception as exc:
        print("offset commit failed: %s" % exc, flush=True)
        return False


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


def query_variants(query):
    """مجموعات كلمات نجرّبها: الكلمة زي ما هي، وكمان مرادفها الإنجليزي لو موجود."""
    needle = normalize(query)
    if not needle:
        return []
    raw_words = needle.split(" ")
    variants = [[w for w in raw_words if len(w) > 1] or [needle]]
    alias = ALIASES.get(needle)
    if alias:
        variants.append([normalize(a) for a in alias])
    else:
        swapped = []
        for word in raw_words:
            al = ALIASES.get(word)
            if al:
                swapped.extend(normalize(a) for a in al)
            else:
                swapped.append(word)
        if swapped != raw_words:
            variants.append(swapped)
    return variants


def search_terms(terms, query):
    variants = query_variants(query)
    if not variants:
        return []
    hits = []
    seen = set()
    for tid in TERM_ORDER:
        term = terms.get(tid)
        if not term or term.get("coming_soon"):
            continue
        for sidx, subject in enumerate(term["subjects"]):
            subj_norm = normalize(subject["name"])
            for fidx, item in enumerate(subject["files"]):
                hay = subj_norm + " " + normalize(item["name"])
                if any(all(w in hay for w in words) for words in variants):
                    key = (tid, sidx, fidx)
                    if key in seen:
                        continue
                    seen.add(key)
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
        self.id = 0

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
    def send(self, chat_id, text, keyboard=None, reply_to=None):
        params = {
            "chat_id": chat_id,
            "text": text,
            "parse_mode": "HTML",
            "link_preview_options": {"is_disabled": True},
        }
        if reply_to:
            params["reply_to_message_id"] = reply_to
            params["allow_sending_without_reply"] = True
        if keyboard is not None:
            params["reply_markup"] = {"inline_keyboard": keyboard}
        return self.call("sendMessage", params)

    def send_document(self, chat_id, file_id, caption, reply_to=None):
        params = {
            "chat_id": chat_id,
            "document": file_id,
            "caption": clip(caption, 1024),
        }
        if reply_to:
            params["reply_to_message_id"] = reply_to
            params["allow_sending_without_reply"] = True
        return self.call("sendDocument", params, timeout=60)

    def send_audio(self, chat_id, file_id, caption, reply_to=None):
        params = {
            "chat_id": chat_id,
            "audio": file_id,
            "caption": clip(caption, 1024),
        }
        if reply_to:
            params["reply_to_message_id"] = reply_to
            params["allow_sending_without_reply"] = True
        return self.call("sendAudio", params, timeout=60)

    def copy(self, chat_id, from_chat_id, message_id):
        """بينسخ رسالة من جروب الألماني زي ما هي — الملف نفسه، من غير رفع تاني."""
        return self.call("copyMessage", {"chat_id": chat_id,
                                         "from_chat_id": from_chat_id,
                                         "message_id": message_id}, timeout=60)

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
def view_main(terms):
    """أول شاشة: التمريض ولا كورس الألماني."""
    text = ("أهلاً يا دكتور 👋\n"
            "اختار تحب تفتح إيه:")
    rows = [[{"text": "🩺 ترمات التمريض", "callback_data": "nurse"}]]
    if GERMAN.get("levels"):
        rows.append([{"text": "🇩🇪 كورس الألماني", "callback_data": "de"}])
    return text, rows


def view_home(terms):
    text = ("🩺 <b>ترمات التمريض</b>\n"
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
    rows.append([{"text": "🔙 رجوع", "callback_data": "home"}])
    return text, rows


def view_term(terms, tid):
    term = terms.get(tid)
    title = TERM_TITLES.get(tid, "الترم " + tid)
    if not term:
        return ("معلش، الترم ده مش موجود.",
                [[{"text": "🔙 رجوع", "callback_data": "nurse"}]])
    if term.get("coming_soon"):
        text = ("⏳ <b>%s</b>\n"
                "الملفات لسه مش مرفوعة على القناة.\n"
                "هنضيفها هنا أول ما تنزل إن شاء الله." % title)
        return text, [[{"text": "🔙 رجوع", "callback_data": "nurse"}]]

    total = sum(len(s["files"]) for s in term["subjects"])
    text = ("📘 <b>%s</b>\n"
            "%d مادة · %d ملف\n\n"
            "اختار المادة:" % (title, len(term["subjects"]), total))
    rows = []
    for idx, subject in enumerate(term["subjects"]):
        label = "%s (%d)" % (clip(subject["name"], 44), len(subject["files"]))
        rows.append([{"text": label, "callback_data": "s:%s:%d" % (tid, idx)}])
    rows.append([{"text": "🔙 رجوع للترمات", "callback_data": "nurse"}])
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
            [[{"text": "🔙 رجوع", "callback_data": "nurse"}]])


def view_search(terms, query):
    hits = search_terms(terms, query)
    if not hits:
        return ("مفيش نتائج لـ «%s».\nجرّب كلمة تانية." % esc(query),
                [[{"text": "🔙 رجوع", "callback_data": "nurse"}]])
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
    rows.append([{"text": "🔙 رجوع", "callback_data": "nurse"}])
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


# ---------------------------------------------------------------- german
def de_level(level):
    return (GERMAN.get("levels") or {}).get(level) or {}


def de_lesson(level, n):
    for lesson in de_level(level).get("lessons") or []:
        if lesson.get("n") == n:
            return lesson
    return None


def view_de_teachers():
    """أول اختيار في قسم الألماني: شرح مين."""
    text = ("🇩🇪 <b>كورس الألماني</b>\n\n"
            "الشرح عندنا بطريقتين، كل واحدة على كتاب مختلف. اختار شرح مين:")
    rows = [
        [{"text": "👨\u200d🏫 هير الطوخي | Netzwerk neu", "callback_data": "de:nz"}],
        [{"text": "👨\u200d🏫 هير ناصر | Menschen", "callback_data": "de:ms"}],
        [{"text": "🏠 القائمة", "callback_data": "home"}],
    ]
    return text, rows


def view_de_levels():
    levels = GERMAN.get("levels") or {}
    if not levels:
        return ("قسم الألماني لسه مش متظبط.",
                [[{"text": "🔙 رجوع", "callback_data": "home"}]])
    text = ("🇩🇪 <b>كورس الألماني</b>\n"
            "كل مستوى 12 ليكسيون: الكورسبوخ والأربيتبوخ والجلوسار وصوتيات الليكسيون.\n\n"
            "اختار المستوى:")
    rows = []
    for level in GERMAN.get("levels_order") or list(levels):
        if level in levels:
            rows.append([{"text": "المستوى %s" % level, "callback_data": "dl:%s:0" % level}])
    for level in GERMAN.get("coming_soon") or []:
        rows.append([{"text": "%s — قريبًا" % level, "callback_data": "soon"}])
    rows.append([{"text": "🔙 رجوع", "callback_data": "home"}])
    return text, rows


# قوائم يوتيوب تابعة لصاحب القناة نفسه، اتأكدنا من عنوانها وعدد فيديوهاتها.
# كتاب Menschen (هويبر) مختلف عن Netzwerk neu، فمفيش ربط برقم الليكسيون.
EXTRA_PLAYLISTS = [
    ("Menschen A1.1", "13", "PLF1VogRxw6wU2Yo7f31LEaVk6TRwKgao-"),
    ("Menschen A1.2", "15", "PLF1VogRxw6wWivbZwdBgyWBFORLM3t7FU"),
    ("Menschen A2.1 · Kursbuch", "12", "PLF1VogRxw6wUB8k5fMDCssBuLozPrBsds"),
    ("Menschen A2.1 · Grammatik", "13", "PLF1VogRxw6wVSwzrZl7eiTYHRUBD9Hh44"),
    ("Menschen A2.2 · Kursbuch", "12", "PLF1VogRxw6wUx5ChgV95Rj7v92BpQARtD"),
    ("Menschen A2.2 · Grammatik", "17", "PLF1VogRxw6wXeJfXrbJV_68HZUS8aMp3z"),
]
EXTRA_CHANNEL = "https://www.youtube.com/@herrnasserabdelshafy4887"


def ms_audio_keys(lesson_key):
    """مفاتيح تراكات درس واحد من Menschen (زي A1.1:L1)."""
    return [k for k in MENSCHEN_AUDIO if k.startswith(lesson_key + ":")]


def ms_audio_sort(key):
    """ترتيب التراكات: رقم التراك لو موجود، وإلا الـcue."""
    item = MENSCHEN_AUDIO.get(key) or {}
    if item.get("order"):
        return (0, item["order"], "")
    return (1, 0, str(item.get("cue") or ""))


def ms_audio_label(book, item):
    """اسم الزرار: cue وصفحة لو معروفين، وإلا اللي مكتوب في اسم الملف نفسه."""
    if item.get("cue") and item.get("page"):
        return u"▶️ %s · cue %s · ص %s" % (book, item["cue"], item["page"])
    return u"▶️ %s · %s" % (book, item.get("label") or item.get("name") or "")


def view_ms_audio(lesson_key):
    """صوتيات درس واحد كملفات منفصلة — مفيش ZIP."""
    keys = ms_audio_keys(lesson_key)
    if not keys:
        return (u"لسه مفيش صوتيات متأكدة للدرس ده.",
                [[{"text": u"🔙 رجوع", "callback_data": "dgn"}]])
    kb = [k for k in keys if ":kb:" in k]
    ab = [k for k in keys if ":ab:" in k]
    parts = lesson_key.split(":")
    text = (u"🎧 <b>صوتيات Menschen %s · %s</b>\n\n"
            u"كورسبوخ: %d تراك · أربيتبوخ: %d تراك.\n"
            u"كل زرار بيبعت تراك واحد بس." % (parts[0], parts[1], len(kb), len(ab)))
    rows = []
    for k in sorted(kb, key=ms_audio_sort):
        rows.append([{"text": ms_audio_label("KB", MENSCHEN_AUDIO[k]), "callback_data": "msf:" + k}])
    for k in sorted(ab, key=ms_audio_sort):
        rows.append([{"text": ms_audio_label("AB", MENSCHEN_AUDIO[k]), "callback_data": "msf:" + k}])
    rows.append([{"text": u"🔙 رجوع", "callback_data": "dgn"}])
    return text, rows


def deliver_ms_audio(bot, chat_id, key):
    item = MENSCHEN_AUDIO.get(key)
    if not item:
        return False
    if item.get("cue") and item.get("page"):
        caption = "%s · cue %s · ص %s" % (item["name"], item["cue"], item["page"])
    else:
        caption = item.get("caption") or item.get("label") or item["name"]
    try:
        bot.send_audio(chat_id, item["file_id"], caption)
        return True
    except Exception:
        return False


def view_de_ms_videos(level):
    """فيديوهات الشرح درس درس — لينكات متأكدة بس، ومفيش ملفات دروس."""
    import json as _json
    path = os.path.join(BASE_DIR, "data", "menschen_video_lessons.json")
    with open(path, encoding="utf-8") as fh:
        d = _json.load(fh)
    lv = (d.get("levels") or {}).get(level) or {}
    lessons = sorted((lv.get("lessons") or {}).items(), key=lambda kv: int(kv[0]))
    if not lessons:
        return ("لسه مفيش فيديوهات متأكدة للمستوى ده.",
                [[{"text": "🔙 رجوع", "callback_data": "dgn"}]])
    text = ("🎬 <b>فيديوهات الشرح · Menschen %s</b>\n\n"
            "دروس ليها فيديو متأكد: <b>%d</b> من %d.\n"
            "دي لينكات شرح بس — ملفات الدرس (PDF) لسه مش موجودة، والصوتيات بتنزل درس درس."
            % (level, len(lessons), lv.get("total", 24)))
    rows = []
    for n, item in lessons:
        title = item.get("title") or ""
        if len(title) > 34:
            title = title[:33] + "…"
        rows.append([{"text": "▶️ Lektion %s — %s" % (n, title), "url": item["url"]}])
    rows.append([{"text": "🔙 رجوع", "callback_data": "dgn"}])
    return text, rows


def ms_lesson_key(level_code, lesson_no):
    return "%s:%s" % (level_code, lesson_no)


def ms_lesson_video(level_code, lesson_no):
    """فيديو الشرح بتاع الدرس — الرقم من عنوان الفيديو نفسه، مش ترتيب البلاي ليست."""
    import json as _json
    path = os.path.join(BASE_DIR, "data", "menschen_video_lessons.json")
    try:
        with open(path, encoding="utf-8") as fh:
            d = _json.load(fh)
    except Exception:
        return None
    level = (level_code or "").split(".")[0]
    return (((d.get("levels") or {}).get(level) or {}).get("lessons") or {}).get(str(lesson_no))


def ms_lesson_audio_key(level_code, lesson_no):
    return "%s:L%s" % (level_code, lesson_no)


def view_ms_level(level_code):
    """مستوى واحد: الليكسيونات بس، وكل ليكسيون تفتح شاشتها."""
    lv = MENSCHEN_LEVELS.get(level_code) or {}
    lessons = lv.get("lessons") or []
    if not lessons:
        return ("لسه مفيش دروس متأكدة للمستوى ده.",
                [[{"text": "🔙 رجوع", "callback_data": "dgn"}]])
    rows = []
    ready = 0
    for n in lessons:
        item = MENSCHEN_LESSONS.get(ms_lesson_key(level_code, n)) or {}
        marks = []
        if all((item.get(b) or {}).get("verified") for b in ("kb", "ab")):
            marks.append("📄")
            ready += 1
        if ms_lesson_video(level_code, n):
            marks.append("▶️")
        if ms_audio_keys(ms_lesson_audio_key(level_code, n)):
            marks.append("🎧")
        label = ("Lektion %d   %s" % (n, " ".join(marks))).strip()
        rows.append([{"text": label, "callback_data": "msl:%s:%d" % (level_code, n)}])
    if MENSCHEN_ROADMAP:
        rows.append([{"text": u"🗺 خطة دراسة A1 — إزاي تمشي في الدروس", "callback_data": "msr:%s" % level_code}])
    rows.append([{"text": "🔙 رجوع", "callback_data": "dgn"}])
    if lv.get("videos_only"):
        text = ("📚 <b>Menschen %s</b>\n\n"
                "%d ليكسيون. كتب المستوى ده لسه مش موجودة، فكل ليكسيون فيها فيديو الشرح بس."
                % (level_code, len(lessons)))
        rows.append([{"text": "🔙 رجوع", "callback_data": "dgn"}])
        return text, rows
    text = ("📚 <b>Menschen %s</b>\n\n"
            "%d ليكسيون. دوس على الليكسيون تفتح شاشتها: فيديو الشرح، وكتب الدرس، "
            "والصوتيات لو نزلت.\n"
            "📄 = كتب الدرس نزلت · ▶️ = فيديو شرح · 🎧 = صوتيات" % (level_code, len(lessons)))
    if ready and ready < len(lessons):
        text += "\n\nنزّلنا %d من %d ليكسيون لحد دلوقتي — الباقي بينزل درس درس." % (ready, len(lessons))
    return text, rows


def view_ms_roadmap(level_code):
    """خطة دراسة A1: اقتراح إيقاع من عندنا، بأرقام دروسنا، ومكتوب فيها إن الفكرة والترتيب الأصلي لـ Frau Hend."""
    r = MENSCHEN_ROADMAP
    if not r:
        return (u"الخطة لسه مش محمّلة.",
                [[{"text": u"🔙 رجوع", "callback_data": "dms:%s" % level_code}]])
    cr = r.get("credit") or {}
    rh = r.get("rhythm") or {}
    lines = [u"🗺 <b>%s</b>" % r.get("title", u"خطة دراسة A1"), ""]
    if cr.get("line"):
        lines.append(u"📌 %s" % cr["line"])
        lines.append("")
    if rh.get("summary"):
        lines.append(u"🗓 <b>الإيقاع</b>: %s" % rh["summary"])
        for d in rh.get("days") or []:
            lines.append(u"• <b>%s</b>: %s" % (d.get("day", ""), d.get("task", "")))
        lines.append("")
    stages = r.get("level_roadmap") or []
    if stages:
        lines.append(u"🎯 <b>المراحل</b>")
        for st in stages:
            lines.append(u"• %s: %s" % (st.get("stage", ""), st.get("focus", "")))
        lines.append("")
    signs = r.get("signs") or []
    if signs:
        lines.append(u"✅ <b>تعرف إنك ماشي كويس لما</b>")
        for s in signs:
            lines.append(u"• %s" % s)
        if r.get("signs_note"):
            lines.append(u"<i>%s</i>" % r["signs_note"])
        lines.append("")
    if r.get("limits"):
        lines.append(u"ℹ️ %s" % r["limits"])
    rows = []
    if cr.get("site"):
        rows.append([{"text": u"🌐 خطة Frau Hend الأصلية", "url": cr["site"]}])
    if cr.get("channel"):
        rows.append([{"text": u"📺 قناتها على تيليجرام", "url": cr["channel"]}])
    rows.append([{"text": u"🔙 رجوع للليكسيونات", "callback_data": "dms:%s" % level_code}])
    return "\n".join(lines), rows


def view_ms_lesson(level_code, lesson_no):
    """شاشة درس واحد: فيديو الشرح + كتب الدرس كملفات منفصلة + صوتيات لو نزلت."""
    key = ms_lesson_key(level_code, lesson_no)
    item = MENSCHEN_LESSONS.get(key) or {}
    video = ms_lesson_video(level_code, lesson_no)
    audio_key = ms_lesson_audio_key(level_code, lesson_no)
    audio = ms_audio_keys(audio_key)
    if not item and not video and not audio:
        return ("لسه مفيش حاجة متأكدة للدرس ده.",
                [[{"text": "🔙 رجوع", "callback_data": "dms:%s" % level_code}]])
    kb, ab = item.get("kb"), item.get("ab")
    lines = ["🎓 <b>Menschen %s · Lektion %s</b>" % (level_code, lesson_no), ""]
    _lvl = MENSCHEN_LEVELS.get(level_code) or {}
    if _lvl.get("videos_only") and video:
        lines.append(u"كتب المستوى ده لسه مش موجودة، فالفيديو هو اللي هنا.")
    if video:
        lines.append("▶️ فيديو الشرح: %s" % video.get("title", ""))
    if kb:
        lines.append("📄 Kursbuch · %d صفحات%s" % (
            kb.get("pdf_pages") or 0,
            (" · ص %s" % kb["printed_pages"]) if kb.get("printed_pages") else ""))
    if ab:
        lines.append("📄 Übungsbuch · %d صفحات%s" % (
            ab.get("pdf_pages") or 0,
            (" · ص %s" % ab["printed_pages"]) if ab.get("printed_pages") else ""))
    unverified = [name for name, x in (("Kursbuch", kb), ("Übungsbuch", ab))
                  if x and not x.get("verified")]
    if unverified:
        lines.append("⏳ %s لسه بيتأكد الصفحات، مش هينزل قبل ما نتأكد منه." % " و".join(unverified))
    if audio:
        lines.append("🎧 صوتيات الدرس · %d تراك" % len(audio))
    gaps = [x.get("gap_note") for x in (kb, ab) if x and x.get("gap_note")]
    if gaps:
        lines.append("")
        for g in gaps:
            lines.append("⚠️ %s" % g)
    if kb or ab:
        lines.append("")
        lines.append("دي صفحات الدرس بس من الملفات اللي بعتها الدكتور، مش الكتاب كامل.")
    rows = []
    if video:
        rows.append([{"text": "▶️ فيديو الشرح · Lektion %s" % lesson_no, "url": video["url"]}])
    if kb and kb.get("verified"):
        rows.append([{"text": "📄 Kursbuch · Lektion %s" % lesson_no,
                      "callback_data": "msd:%s:kb" % key}])
    if ab and ab.get("verified"):
        rows.append([{"text": "📄 Übungsbuch · Lektion %s" % lesson_no,
                      "callback_data": "msd:%s:ab" % key}])
    if audio:
        rows.append([{"text": "🎧 صوتيات الدرس · Lektion %s" % lesson_no,
                      "callback_data": "msa:%s" % audio_key}])
    rows.append([{"text": "🔙 رجوع للليكسيونات", "callback_data": "dms:%s" % level_code}])
    return "\n".join(lines), rows


def deliver_ms_lesson_file(bot, chat_id, key, book):
    item = (MENSCHEN_LESSONS.get(key) or {}).get(book)
    if not item or not item.get("file_id") or not item.get("verified"):
        return False
    try:
        bot.send_document(chat_id, item["file_id"], item.get("caption") or item.get("name") or "")
        return True
    except Exception:
        return False


def view_de_extra():
    """قسم هير ناصر: الليكسيونات بس. الفيديوهات جوه الدرس نفسه، مش لينكات على الهبوط."""
    text = ("📺 <b>شرح إضافي | هير ناصر</b>\n\n"
            "شرح بالعربي للألماني من قناة Herr Nasser Abd Elshafy، على كتاب "
            "<b>Menschen</b> (هويبر) — كتاب مختلف عن Netzwerk neu اللي بنمشي عليه.\n"
            "ده شرح زيادة، مش بديل لكتب الكورس، وترتيب الليكسيونات فيه مش زي ترتيبنا.\n\n"
            "اختار المستوى، وبعدها الليكسيون: فيديو الشرح جوه الدرس نفسه.")
    rows = []
    for _code in sorted(MENSCHEN_LEVELS):
        _lv = MENSCHEN_LEVELS.get(_code) or {}
        rows.append([{"text": "📚 Menschen %s — الليكسيونات (%d)" % (_code, len(_lv.get("lessons") or [])),
                      "callback_data": "dms:%s" % _code}])
    rows.append([{"text": u"📺 القناة على يوتيوب", "url": EXTRA_CHANNEL}])
    rows.append([{"text": "🔙 رجوع", "callback_data": "de"}])
    return text, rows


def view_de_lessons(level):
    data = de_level(level)
    lessons = data.get("lessons") or []
    if not lessons:
        return ("المستوى ده مش موجود دلوقتي.",
                [[{"text": "🔙 رجوع", "callback_data": "de"}]])
    rows = []
    for lesson in lessons:
        label = "Lektion %d · %s" % (lesson["n"], lesson.get("title") or "")
        rows.append([{"text": clip(label, 60),
                      "callback_data": "dn:%s:%d" % (level, lesson["n"])}])
    rows.append([{"text": "🔙 رجوع للمستويات", "callback_data": "de"}])
    text = ("<b>%s</b> · %d ليكسيون\n"
            "دوس على الليكسيون تشوف كتبه وصوتياته." % (level, len(lessons)))
    return text, rows


def lesson_slice(level, n, book):
    """file_id لشريحة الدرس لو اتعملت (data/german_slices.json)."""
    return (SLICES.get("%s:%d:%s" % (level, n, book)) or {}).get("file_id")


def lesson_videos(level, n):
    return ((VIDEOS.get("levels") or {}).get(level) or {}).get(str(n)) or []


def quiz_questions(level, n):
    """الأسئلة الثلاثة اللي على الليكسيون ده (data/german_quiz.json)."""
    return ((QUIZ.get(level) or {}).get(str(n)) or [])


def study_order(level, n, lesson, has_slices, has_audio):
    """ترتيب مذاكرة قصير مبني على اللي متاح فعلاً في الليكسيون."""
    steps = []
    if lesson_videos(level, n):
        steps.append("شوف الفيديو")
    if has_slices:
        steps.append("اقرا صفحات الدرس")
    if has_audio:
        steps.append("اسمع الصوتيات")
    steps.append("حل تمارين Übungsbuch")
    return " ← ".join(steps)


def send_quiz_question(bot, chat_id, level, n, idx):
    """بيبعت سؤال من أسئلة الليكسيون، أو نتيجة الاختبار لو خلص."""
    questions = quiz_questions(level, n)
    lesson = de_lesson(level, n)
    title = "%s · Lektion %d" % (level, lesson["n"] if lesson else n)
    if not questions:
        bot.send(chat_id, "مفيش أسئلة للليكسيون ده لسه.",
                 [[{"text": "🔙 رجوع للدرس", "callback_data": "dn:%s:%d" % (level, n)}]])
        return
    if idx >= len(questions):
        bot.send(chat_id, "🎉 خلصت أسئلة <b>%s</b>.\nتحب تعيدها ولا ترجع للدرس؟" % esc(title),
                 [[{"text": "🔄 أعد الاختبار", "callback_data": "dg:%s:%d:qz" % (level, n)}],
                  [{"text": "🔙 رجوع للدرس", "callback_data": "dn:%s:%d" % (level, n)}]])
        return
    item = questions[idx]
    rows = []
    for i, option in enumerate(item.get("o") or []):
        rows.append([{"text": option,
                      "callback_data": "dg:%s:%d:qa:%d:%d" % (level, n, idx, i)}])
    rows.append([{"text": "🔙 رجوع للدرس", "callback_data": "dn:%s:%d" % (level, n)}])
    text = ("🧠 <b>اختبر نفسك · %s</b>\n"
            "سؤال %d من %d\n\n%s") % (esc(title), idx + 1, len(questions), esc(item["q"]))
    bot.send(chat_id, text, rows)


def answer_quiz(bot, chat_id, level, n, idx, choice):
    """بيقيّم الإجابة، ويوضح سببها، وبعدها بيكمل للسؤال اللي بعده."""
    questions = quiz_questions(level, n)
    if idx >= len(questions):
        send_quiz_question(bot, chat_id, level, n, 0)
        return
    item = questions[idx]
    options = item.get("o") or []
    correct = item.get("a", 0)
    right = (choice == correct)
    head = "✅ صح" if right else "❌ الإجابة الصح: %s" % esc(options[correct])
    text = "%s\n\n<b>ليه؟</b> %s" % (head, esc(item.get("why") or ""))
    if right:
        text = "%s\n\n<b>ليه؟</b> %s" % (head, esc(item.get("why") or ""))
    bot.send(chat_id, text)
    send_quiz_question(bot, chat_id, level, n, idx + 1)


def ltr_pages(pages):
    # Keep the start and end ordered in both right-to-left text and buttons.
    return "\u2066%s\u2069" % pages


# الاسم الألماني للكتاب ومعناه بالعربي، عشان الأزرار تبقى مفهومة للاتنين.
BOOK_AR = {"kb": "كتاب الشرح", "ab": "كتاب التمارين"}


def book_label(book):
    """الاسم الألماني | الترجمة — زي Kursbuch | كتاب الشرح."""
    name = "Kursbuch" if book == "kb" else "Übungsbuch"
    return "%s | %s" % (name, BOOK_AR[book])


def view_de_lesson(level, n):
    lesson = de_lesson(level, n)
    if not lesson:
        return ("الليكسيون ده مش موجود.",
                [[{"text": "🔙 رجوع", "callback_data": "dl:%s:0" % level}]])
    title = "Lektion %d — %s" % (lesson["n"], lesson.get("title") or "")
    lines = ["🇩🇪 <b>%s · %s</b>" % (level, esc(title)), ""]

    # 1) صفحات الدرس
    lines.append("<b>📘 صفحات الدرس</b>")
    page_buttons = []
    for book, label, icon, action in (("kb", "Kursbuch", "📘", "sk"),
                                      ("ab", "Arbeitsbuch", "📗", "sa")):
        if not lesson_slice(level, n, book):
            continue
        pages = lesson.get(book + "_pages")
        detail = "ص %s" % ltr_pages(pages) if pages else "صفحات الدرس"
        lines.append("• %s: %s" % (book_label(book), detail))
        page_buttons.append({"text": "📄 PDF · %s · %s" % (book_label(book), detail),
                             "callback_data": "dg:%s:%d:%s" % (level, n, action)})
    if not page_buttons:
        lines.append("صفحات الدرس لوحدها لسه مش متاحة. لو محتاج الكتاب كامل، هتلاقيه تحت.")
    elif len(page_buttons) == 1:
        lines.append("صفحات الكتاب التاني لسه مش متاحة لوحدها.")
    lines.append("")

    # 2) الصوتيات
    lines.append("<b>🎧 الصوتيات</b>")
    for kind, name in (("kb", "Kursbuch"), ("ab", "Arbeitsbuch")):
        ids = lesson.get(kind + "_audio") or []
        label = lesson.get(kind + "_audio_label")
        if not label:
            continue
        if not ids:
            lines.append("• %s: لسه مش مرفوع في الجروب" % name)
            continue
        missing = lesson.get(kind + "_audio_missing") or []
        extra = (" · ناقص %d تراك مش مرفوعة" % len(missing)) if missing else ""
        lines.append("• %s: %d تراك%s" % (book_label(kind), len(ids), extra))
    lines.append("")

    # 3) فيديو الشرح
    vids = lesson_videos(level, n)
    lines.append("<b>🎬 شرح الفيديو</b>")
    if vids:
        lines.append("• %d %s على يوتيوب" % (len(vids), "محاضرة" if len(vids) == 1 else "محاضرات"))
    elif level == "A2":
        lines.append("• مفيش فيديو شرح لكل ليكسيون في A2 (فيه بلاي ليست عامة بس)")
    else:
        lines.append("• لسه مفيش فيديو للليكسيون ده")
    lines.append("")

    # 4) الجلوسار
    lines.append("<b>📖 الجلوسار</b>")
    lines.append("• ألماني–عربي · فصل %s" % lesson.get("glossar_chapter"))
    lines.append("")

    # 5) ترتيب المذاكرة: سطر واحد بيقول يبدأ بإيه حسب اللي متاح في الدرس
    order = study_order(level, n, lesson,
                        bool(page_buttons),
                        bool(lesson.get("kb_audio") or lesson.get("ab_audio")))
    lines.append("<b>🧭 ذاكر بالترتيب</b>")
    lines.append("• %s" % order)

    # زر واحد في كل سطر: الاسم الألماني ومعاه ترجمته بيبقوا طويلين على سطر فيه زرين.
    rows = []
    for button in page_buttons:
        rows.append([button])
    if lesson.get("kb_audio"):
        rows.append([{"text": "🎧 أوديو · %s (%d)" % (book_label("kb"), len(lesson["kb_audio"])),
                      "callback_data": "dg:%s:%d:ka" % (level, lesson["n"])}])
    if lesson.get("ab_audio"):
        rows.append([{"text": "🎧 أوديو · %s (%d)" % (book_label("ab"), len(lesson["ab_audio"])),
                      "callback_data": "dg:%s:%d:aa" % (level, lesson["n"])}])
    if vids:
        rows.append([{"text": "🎬 فيديو الشرح (%d)" % len(vids),
                      "callback_data": "dg:%s:%d:v" % (level, lesson["n"])}])
    rows.append([{"text": "📖 Glossar | الجلوسار ألماني–عربي", "callback_data": "dg:%s:%d:g" % (level, lesson["n"])}])
    if de_level(level).get("glossar_en"):
        rows.append([{"text": "🇬🇧 Glossar | الجلوسار إنجليزي", "callback_data": "dg:%s:%d:ge" % (level, lesson["n"])}])
    rows.append([{"text": "📚 الكتاب كامل: %s" % book_label("kb"),
                  "callback_data": "dg:%s:%d:wk" % (level, lesson["n"])}])
    rows.append([{"text": "📚 الكتاب كامل: %s" % book_label("ab"),
                  "callback_data": "dg:%s:%d:wa" % (level, lesson["n"])}])
    if quiz_questions(level, lesson["n"]):
        rows.append([{"text": "🧠 اختبر نفسك (%d أسئلة)" % len(quiz_questions(level, lesson["n"])),
                      "callback_data": "dg:%s:%d:qz" % (level, lesson["n"])}])
    rows.append([{"text": "🔙 رجوع للليكسيونات", "callback_data": "dl:%s:0" % level}])
    return "\n".join(lines), rows


def copy_with_retry(bot, chat_id, message_id, tries=4):
    """بينسخ رسالة، ولو تليجرام قال استنى (429) بنستنى ونحاول تاني."""
    for attempt in range(tries):
        try:
            return bot.copy(chat_id, GERMAN.get("group_id"), message_id)
        except ApiError as exc:
            if exc.code == 429 and attempt + 1 < tries:
                wait = 3
                params = exc.payload.get("parameters") or {}
                try:
                    wait = int(params.get("retry_after") or wait)
                except (TypeError, ValueError):
                    pass
                time.sleep(min(wait + 1, 30))
                continue
            raise
    return None


def send_group_message(bot, chat_id, message_id, label):
    """بيبعت الملف من الجروب. لو تليجرام رفض، بنبعت اللينك بدله."""
    try:
        copy_with_retry(bot, chat_id, message_id)
        return True
    except ApiError as exc:
        print("german copy failed (%s, message %s): %s" % (label, message_id, exc), flush=True)
    except Exception as exc:
        print("german copy crash (%s, message %s): %s" % (label, message_id, exc), flush=True)
    bot.send(chat_id,
             "📄 <b>%s</b>\nمقدرتش أبعته من الجروب دلوقتي، ده لينكه:\n"
             "https://t.me/c/%s/%s" % (esc(label), GERMAN.get("group_id"), message_id),
             [[{"text": "🏠 القائمة", "callback_data": "home"}]])
    return False


def deliver_german(bot, chat_id, level, n, kind, extra=None):
    """بينفّذ طلب من شاشة الليكسيون: كتاب، جلوسار، صوتيات، ولا اختبار."""
    extra = extra or []
    data = de_level(level)
    lesson = de_lesson(level, n)
    if not data or not lesson:
        bot.send(chat_id, "معلش، الليكسيون ده مش موجود.",
                 [[{"text": "🔙 رجوع", "callback_data": "de"}]])
        return
    head = "%s · Lektion %d — %s" % (level, lesson["n"], lesson.get("title") or "")

    if kind == "qz":
        send_quiz_question(bot, chat_id, level, n, 0)
        return

    if kind == "qa":
        try:
            idx, choice = int(extra[0]), int(extra[1])
        except (IndexError, ValueError):
            send_quiz_question(bot, chat_id, level, n, 0)
            return
        answer_quiz(bot, chat_id, level, n, idx, choice)
        return

    if kind in ("sk", "sa", "kb", "ab", "wk", "wa"):
        book = "kb" if kind in ("sk", "kb", "wk") else "ab"
        label = book_label(book)
        back = [[{"text": "🔙 رجوع للدرس", "callback_data": "dn:%s:%d" % (level, n)}]]
        if kind in ("wk", "wa"):
            message_id = data.get(book)
            if not message_id:
                bot.send(chat_id, "الكتاب الكامل مش موجود في الجروب.", back)
                return
            bot.send(chat_id, "📚 <b>%s %s</b> · الكتاب كامل" % (label, level))
            send_group_message(bot, chat_id, message_id, label)
            return

        # Older kb/ab buttons also showed page ranges; treat them as slice requests.
        slice_id = lesson_slice(level, n, book)
        if not slice_id:
            bot.send(chat_id, "صفحات الدرس لوحدها لسه مش متاحة. زر الكتاب الكامل موجود في شاشة الدرس.", back)
            return
        pages = lesson.get(book + "_pages")
        note = ("\nصفحات الليكسيون: %s" % ltr_pages(pages)) if pages else ""
        try:
            bot.send_document(chat_id, slice_id, "%s · %s%s" % (label, head, note))
        except (ApiError, OSError, ValueError) as exc:
            print("lesson slice delivery failed (%s, lesson %d, %s): %s" % (
                level, n, book, type(exc).__name__), flush=True)
            bot.send(chat_id, "مقدرتش أبعت صفحات الدرس دلوقتي. جرّب تاني بعد شوية.", back)
        return

    if kind in ("g", "ge"):
        message_id = data.get("glossar_ar" if kind == "g" else "glossar_en")
        if not message_id:
            bot.send(chat_id, "الجلوسار ده مش موجود في الجروب.",
                     [[{"text": "🔙 رجوع", "callback_data": "dn:%s:%d" % (level, n)}]])
            return
        bot.send(chat_id, "📖 <b>Glossar</b> — %s\nكلمات فصل %s" % (
            esc(head), lesson.get("glossar_chapter")))
        send_group_message(bot, chat_id, message_id, "Glossar")
        return

    if kind == "v":
        vids = lesson_videos(level, n)
        if not vids:
            bot.send(chat_id, "مفيش فيديو شرح للليكسيون ده.",
                     [[{"text": "🔙 رجوع", "callback_data": "dn:%s:%d" % (level, n)}]])
            return
        rows = [[{"text": v["label"] or "فيديو", "url": v["url"]}] for v in vids]
        rows.append([{"text": "🔙 رجوع للليكسيون", "callback_data": "dn:%s:%d" % (level, n)}])
        bot.send(chat_id, "🎬 <b>شرح %s · Lektion %d</b>\n%s" % (
            level, lesson["n"], esc(lesson.get("title") or "")), rows)
        return

    if kind in ("ka", "aa"):
        ids = lesson.get("kb_audio" if kind == "ka" else "ab_audio") or []
        label = lesson.get("kb_audio_label" if kind == "ka" else "ab_audio_label") or ""
        missing = lesson.get("kb_audio_missing" if kind == "ka" else "ab_audio_missing") or []
        if not ids:
            bot.send(chat_id,
                     "🎧 صوتيات %s لليكسيون ده لسه مش مرفوعة في الجروب."
                     % ("الكورسبوخ" if kind == "ka" else "الأربيتبوخ"),
                     [[{"text": "🔙 رجوع", "callback_data": "dn:%s:%d" % (level, n)}]])
            return
        lines = ["🎧 <b>%s</b>" % esc(label), "%s" % esc(head),
                 "هبعتلك %d تراك ورا بعض." % len(ids)]
        if missing:
            lines.append("⚠️ مش مرفوع في الجروب: %s" % ", ".join("%03d" % t for t in missing))
        bot.send(chat_id, "\n".join(lines))
        for message_id in ids:
            try:
                copy_with_retry(bot, chat_id, message_id)
            except ApiError as exc:
                print("audio copy failed (%s): %s" % (message_id, exc), flush=True)
            except Exception as exc:
                print("audio copy crash (%s): %s" % (message_id, exc), flush=True)
            time.sleep(SEND_PAUSE)
        return

    bot.send(chat_id, "مش فاهم الطلب ده.",
             [[{"text": "🔙 رجوع", "callback_data": "dn:%s:%d" % (level, n)}]])


# ---------------------------------------------------------------- updates
def is_private(message):
    chat = message.get("chat") or {}
    return chat.get("type") == "private"


def is_group(message):
    chat = message.get("chat") or {}
    return chat.get("type") in ("group", "supergroup")


# ---------------------------------------------------------------- groups
GROUP_HELP = ("أهلاً 👋 أنا MoO، بوت مذكرات قناة @Mo_ohtadi.\n"
              "نادِني «Instinct» أو «MoO» ومعاهم كلمة من اسم الملف أو المادة وأنا أبعتلك "
              "الملف هنا (مثال: Instinct التهاب رئوي).\n"
              "ولو عايز تتفرج على كل حاجة: /start في الشات الخاص.")

# أسماء البوت اللي بنعتبرها نداء ليه. "mo" لوحدها بنداء "يا" بس.
_STRONG_NAMES = ("moonursebot", "moo", "موو", "مو", "امو", "أمو")
_ALL_NAMES = _STRONG_NAMES + ("mo",)
_EDGE = r"(?:^|[\s،,.:!؟?()\[\]«»\"'-])"
_TAIL = r"(?=$|[\s،,.:!؟?()\[\]«»\"'-])"


def _alt(names):
    return "(?:" + "|".join(re.escape(n) for n in names) + ")"


def is_mentioned(text, username):
    """هل الرسالة بتنادي البوت؟ @username، أو «يا MoO»، أو الاسم لوحده كلمة."""
    low = (text or "").lower()
    if username and ("@" + username.lower()) in low:
        return True
    if re.search(_EDGE + r"يا\s+" + _alt(_ALL_NAMES) + _TAIL, low):
        return True
    return bool(re.search(_EDGE + _alt(_STRONG_NAMES) + _TAIL, low))


# اسم تاني بيتنادى بيه في الجروب: «Instinct» / «انستينكت»
_TRIGGER_RE = r"(?:instinct\w*|[اإ]نستينكت|[اإ]نستنكت)"
_TRIGGER_TOKENS = ("instinct", "انستينكت", "انستنكت")


def has_trigger_word(text):
    """هل الرسالة فيها «Instinct» أو «انستينكت»؟"""
    for token in re.findall(r"\w+", normalize(text)):
        if token in _TRIGGER_TOKENS or token.startswith("instinct"):
            return True
    return False


def is_addressed(text, username):
    """كل الطرق اللي بتخلّي البوت يرد: اسمه، أو اسم تاني، أو رد على رسالة منه."""
    return is_mentioned(text, username) or has_trigger_word(text)


def strip_addressing(text, username):
    """شيل المنشن والنداء من الرسالة، ونرجّع الكلمة اللي فاضلة."""
    out = text or ""
    if username:
        out = re.sub(r"@" + re.escape(username), " ", out, flags=re.I)
    out = re.sub(_EDGE + r"يا\s+" + _alt(_ALL_NAMES) + _TAIL, " ", out, flags=re.I)
    out = re.sub(_EDGE + _TRIGGER_RE + _TAIL, " ", out, flags=re.I)
    out = re.sub(r"^\s*" + _alt(_ALL_NAMES) + _TAIL, " ", out, flags=re.I)
    out = re.sub(r"^\s*[،,.:!؟?]+\s*", "", out)
    return re.sub(r"\s+", " ", out).strip()


def group_send_item(bot, chat_id, tid, item, reply_to=None):
    """بيبعت الملف نفسه في الجروب لو معانا file_id، وإلا اللينك."""
    file_id = item.get("file_id")
    if file_id:
        caption = "%s\n%s · %s" % (item["name"], TERM_TITLES.get(tid, ""), item["size"])
        try:
            bot.send_document(chat_id, file_id, caption, reply_to=reply_to)
            return
        except ApiError as exc:
            print("group sendDocument failed for id %s: %s" % (item["id"], exc), flush=True)
    bot.send(chat_id, "📄 <b>%s</b> — %s\n%s" % (
        esc(item["name"]), esc(item["size"]), file_link(item["id"])), reply_to=reply_to)


def parse_german_start_payload(payload):
    """بيقرا حمولة /start اللي جاية من زر الجروب: de_A1_1."""
    m = re.match(r"^de_(A1|A2)_(\d{1,2})$", (payload or "").strip(), re.I)
    if not m:
        return None
    level = m.group(1).upper()
    n = int(m.group(2))
    if not (1 <= n <= 12):
        return None
    return level, n


def parse_german_lesson_request(text):
    """بيستخرج (المستوى، رقم الليكسيون) من طلب زي «a1 الدرس الاول».
    بيرجع None لو الرسالة مش طلب درس ألماني، عشان البحث العادي يفضل زي ما هو."""
    if not text:
        return None
    low = text.lower()
    # المستوى: a1 / a2 / a 1
    level = None
    for cand in ("a1", "a2"):
        if re.search(r"(?<![a-z0-9])a\s?%s(?![0-9])" % cand[1], low):
            level = cand.upper()
            break
    if not level:
        return None
    # أرقام عربية-هندية (١٢) أو لاتينية (12)
    norm = text.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789"))
    has_lesson_cue = bool(re.search(r"درس|ليكسيون|lektion", low))
    # الأعداد الترتيبية، الأطول الأول
    ordinals = [
        (("الثاني عشر", "التاني عشر", "الحادي عشر", "الحادى عشر"), 12),
        (("الحادي عشر", "الحادى عشر"), 11),
        (("الاول", "الأول", "اول", "أول"), 1),
        (("الثاني", "التاني", "تاني"), 2),
        (("الثالث", "التالت", "تالت"), 3),
        (("الرابع", "رابع"), 4),
        (("الخامس", "خامس"), 5),
        (("السادس", "سادس"), 6),
        (("السابع", "سابع"), 7),
        (("الثامن", "تامن", "الثمن"), 8),
        (("التاسع", "تاسع"), 9),
        (("العاشر", "عاشر"), 10),
    ]
    n = None
    if "الثاني عشر" in text or "التاني عشر" in text:
        n = 12
    elif "الحادي عشر" in text or "الحادى عشر" in text:
        n = 11
    if n is None:
        for words, value in ordinals:
            if any(w in text for w in words):
                n = value
                break
    if n is None:
        m = re.search(r"(?:درس|ليكسيون|lektion)\s*(\d{1,2})", norm, re.I)
        if m:
            n = int(m.group(1))
        elif has_lesson_cue:
            m = re.search(r"\b(\d{1,2})\b", norm)
            if m:
                n = int(m.group(1))
    if n is None or not (1 <= n <= 12):
        return None
    return level, n


def group_lesson_reply(bot, chat_id, level, n, reply_to=None):
    """في الجروب: بنبعت زر بيفتح الدرس في الشات الخاص، مش الملفات نفسها."""
    lesson = de_lesson(level, n)
    if not lesson:
        return False
    title = "%s · Lektion %d — %s" % (level, n, lesson.get("title") or "")
    payload = "de_%s_%d" % (level, n)
    url = "https://t.me/%s?start=%s" % (bot.username or "", payload)
    text = ("🇩🇪 <b>%s</b>\n"
            "افتح الدرس في الشات الخاص، وهتلاقي الصفحات والصوتيات والجلوسار والاختبار." % esc(title))
    bot.send(chat_id, text, [[{"text": "📂 افتح الدرس في الشات الخاص", "url": url}]],
             reply_to=reply_to)
    return True


def view_de_lesson_link(level, n):
    """يفتح الليكسيون اللي جاي من لينك /start de_A1_1 بعد التأكد من العضوية."""
    if not de_lesson(level, n):
        return ("الليكسيون ده مش موجود.",
                [[{"text": "🔙 رجوع", "callback_data": "de"}]])
    return view_de_lesson(level, n)


def group_reply(bot, terms, chat_id, query, reply_to=None):
    # طلب الدرس بيتعامل معاه في جروب الألماني بس؛ أي جروب تاني بيفضل بحث عادي.
    if chat_id == GERMAN.get("group_id"):
        requested = parse_german_lesson_request(query)
        if requested and group_lesson_reply(bot, chat_id, requested[0], requested[1], reply_to=reply_to):
            return
    hits = search_terms(terms, query)[:GROUP_RESULTS]
    if not hits:
        bot.send(chat_id, ("مفيش نتائج لـ «%s».\n"
                           "جرّب كلمة من اسم الملف أو المادة — عربي أو إنجليزي." % esc(query)),
                 reply_to=reply_to)
        return
    if len(hits) > 1:
        bot.send(chat_id, "🔍 لقيت %d ملف لـ «%s»:" % (len(hits), esc(query)), reply_to=reply_to)
    for tid, sidx, fidx, sname, item in hits:
        group_send_item(bot, chat_id, tid, item, reply_to=reply_to)


def handle_group(bot, terms, message):
    """في الجروبات: بنرد بس لما حد ينادي البوت، والرد بيروح كرد على الرسالة نفسها.
    كل رسالة تانية بتتقرا في صمت ومابيتقالش عليها حاجة."""
    chat = message.get("chat") or {}
    chat_id = chat.get("id")
    sender = message.get("from") or {}
    if sender.get("is_bot"):
        return
    text = (message.get("text") or "").strip()
    reply_to = message.get("message_id")
    replied = message.get("reply_to_message") or {}
    replies_to_bot = bool(replied) and (replied.get("from") or {}).get("id") == bot.id
    if not replies_to_bot and not is_addressed(text, bot.username):
        return

    if text.startswith("/"):
        head = text.split()[0]
        command = head.split("@")[0].lower()
        args = text[len(head):].strip()
        if command in ("/start", "/menu", "/terms", "/help"):
            bot.send(chat_id, GROUP_HELP, reply_to=reply_to)
            return
        if command != "/search":
            return
        query = args
    else:
        query = strip_addressing(text, bot.username)

    if not query:
        bot.send(chat_id, GROUP_HELP, reply_to=reply_to)
        return
    group_reply(bot, terms, chat_id, query, reply_to=reply_to)


def can_access_german(bot, chat_id, sender_id):
    group_id = GERMAN.get("group_id")
    if not group_id or not sender_id or sender_id != chat_id:
        return False
    try:
        member = bot.call("getChatMember", {"chat_id": group_id,
                                           "user_id": sender_id}, timeout=5)
    except (ApiError, OSError, ValueError):
        return False
    if not isinstance(member, dict):
        return False
    status = member.get("status")
    return status in ("creator", "administrator", "member") or (
        status == "restricted" and member.get("is_member") is True)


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
            if data in ("de", "de:nz", "de:ms", "soon", "dgn") or data.startswith(("dl:", "dn:", "dg:", "msa:", "msf:", "dmv:", "msl:", "msd:", "dms:", "msr:")):
                if not can_access_german(bot, chat_id, (cb.get("from") or {}).get("id")):
                    bot.call("answerCallbackQuery", {
                        "callback_query_id": cb["id"], "show_alert": True,
                        "text": "الكورس لأعضاء الجروب. لو أنت عضو، جرّب تاني بعد شوية.",
                    })
                    return
            if data == "noop":
                bot.call("answerCallbackQuery", {"callback_query_id": cb["id"]})
                return
            if data.startswith("f:"):
                bot.call("answerCallbackQuery", {"callback_query_id": cb["id"]})
                deliver_file(bot, terms, chat_id, data)
                return
            if data == "home":
                text, kb = view_main(terms)
            elif data == "nurse":
                text, kb = view_home(terms)
            elif data == "de":
                text, kb = view_de_teachers()
            elif data == "de:nz":
                text, kb = view_de_levels()
            elif data == "de:ms":
                text, kb = view_de_extra()
            elif data == "soon":
                text, kb = ("لسه بنجهز المستوى ده 🌱\nأول ما يبقى جاهز هتلاقيه هنا.",
                            [[{"text": "🔙 رجوع", "callback_data": "de"}]])
            elif data == "dgn":
                text, kb = view_de_extra()
            elif data.startswith("dmv:"):
                text, kb = view_de_ms_videos(data.split(":")[1])
            elif data.startswith("dms:"):
                text, kb = view_ms_level(data.split(":")[1])
            elif data.startswith("msr:"):
                text, kb = view_ms_roadmap(data.split(":")[1])
            elif data.startswith("msl:"):
                _p = data.split(":")
                text, kb = view_ms_lesson(_p[1], _p[2])
            elif data.startswith("msd:"):
                _p = data.split(":")
                bot.call("answerCallbackQuery", {"callback_query_id": cb["id"],
                                                 "text": "ثانية واحدة…"})
                if not deliver_ms_lesson_file(bot, chat_id, "%s:%s" % (_p[1], _p[2]), _p[3]):
                    bot.send_message(chat_id, "مش قادر أبعت الملف ده دلوقتي، جرّب تاني.")
                return
            elif data.startswith("msa:"):
                text, kb = view_ms_audio(data[4:])
            elif data.startswith("msf:"):
                bot.call("answerCallbackQuery", {"callback_query_id": cb["id"],
                                                 "text": "ثانية واحدة…"})
                if not deliver_ms_audio(bot, chat_id, data[4:]):
                    bot.send_message(chat_id, "مش قادر أبعت التراك ده دلوقتي، جرّب تاني.")
                return
            elif data.startswith("dl:"):
                level = data.split(":")[1]
                text, kb = view_de_lessons(level)
            elif data.startswith("dn:"):
                _, level, num = data.split(":")
                text, kb = view_de_lesson(level, int(num))
            elif data.startswith("dg:"):
                parts = data.split(":")
                _, level, num, kind = parts[0], parts[1], parts[2], parts[3]
                bot.call("answerCallbackQuery", {"callback_query_id": cb["id"],
                                                 "text": "ثانية واحدة، بجهزه…"})
                deliver_german(bot, chat_id, level, int(num), kind, parts[4:])
                return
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
                text, kb = view_main(terms)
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
    if not message:
        return
    if is_group(message):
        handle_group(bot, terms, message)
        return
    if not is_private(message):
        return
    chat_id = message["chat"]["id"]
    text = (message.get("text") or "").strip()
    if not text:
        return
    if text.startswith("/"):
        command = text.split()[0].split("@")[0].lower()
        args = text[len(text.split()[0]):].strip()
        if command in ("/start", "/menu", "/terms"):
            link = parse_german_start_payload(args)
            if link:
                if not can_access_german(bot, chat_id, chat_id):
                    bot.send(chat_id, "الكورس لأعضاء جروب 🇪🇬Deutsch Gemeinsam🇩🇪.\n"
                                     "لو أنت عضو، جرّب تاني بعد شوية.",
                             [[{"text": "🏠 القائمة", "callback_data": "home"}]])
                    return
                body, kb = view_de_lesson_link(link[0], link[1])
                bot.send(chat_id, body, kb)
                return
            body, kb = view_main(terms)
            bot.send(chat_id, body, kb)
        elif command == "/help":
            bot.send(chat_id,
                     "البوت فيه حاجتين:\n\n"
                     "🩺 ترمات التمريض — مذكرات الكلية من قناة @Mo_ohtadi\n"
                     "🇩🇪 كورس الألماني — A1 وA2: الكورسبوخ والأربيتبوخ والجلوسار وصوتيات كل ليكسيون\n\n"
                     "/start — القائمة الرئيسية\n"
                     "/search كلمة — بحث في ملفات التمريض\n\n"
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


def prime_backlog(bot, terms, state):
    """أول تشغيل (مفيش offset محفوظ): بنرد على اللي اتبعت والبوت واقف (آخر 6 ساعات)."""
    offset = 0
    try:
        pending = bot.call("getUpdates", {"offset": 0, "timeout": 0, "limit": 50,
                                          "allowed_updates": ["message", "callback_query"]}) or []
    except ApiError as exc:
        print("priming getUpdates: %s" % exc, flush=True)
        return 0
    cutoff = time.time() - 6 * 3600
    answered = 0
    for update in pending:
        offset = update["update_id"] + 1
        stamp = (update.get("message") or {}).get("date") or \
                ((update.get("callback_query") or {}).get("message") or {}).get("date") or 0
        if stamp and stamp < cutoff:
            continue
        # منردّش على منشنات قديمة في الجروبات: أول ما الجوب يبدأ الجروب ميتغرقش
        if ((update.get("message") or {}).get("chat") or {}).get("type") in ("group", "supergroup"):
            continue
        try:
            handle_update(bot, terms, update, state)
            answered += 1
        except Exception:
            print("backlog handler crash:\n%s" % traceback.format_exc(), flush=True)
    print("answered %d message(s) sent while the bot was down" % answered, flush=True)
    if offset:
        save_offset(offset)
    return offset


def process_updates(bot, terms, updates, state, offset, retries):
    """بيمشي على الدفعة بالترتيب. الـ offset مابيتقدّمش غير بعد ما الرد يتبعت،
    فلو الإرسال فشل الرسالة بتيجي تاني في الـ poll اللي بعده."""
    for update in updates:
        uid = update["update_id"]
        try:
            handle_update(bot, terms, update, state)
        except ApiError as exc:
            retries[uid] = retries.get(uid, 0) + 1
            print("handler api error on update %d (try %d): %s" % (uid, retries[uid], exc), flush=True)
            if retries[uid] < 3:
                return offset
            print("giving up on update %d after %d tries" % (uid, retries[uid]), flush=True)
        except Exception:
            print("handler crash:\n%s" % traceback.format_exc(), flush=True)
        offset = max(offset or 0, uid + 1)
        save_offset(offset)
    return offset


def poll_forever(bot, terms, deadline):
    state = {}
    offset = None
    if not bot.username:
        me = bot.call("getMe")
        bot.username = me.get("username", "")
        bot.id = me.get("id", 0)
        print("bot @%s (id %s) starting — build 2026-12-12: group mentions and replies"
              % (bot.username, bot.id), flush=True)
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

    # الـ offset محفوظ في state/offset.json وجوه الريبو: الجوب الجديد بيكمّل من
    # نفس المكان بدل ما يعالج نفس الرسايل تاني. أول تشغيل بس هو اللي بيبدأ من 0.
    offset = load_offset()
    if offset:
        print("resuming from saved offset %d" % offset, flush=True)
    else:
        offset = prime_backlog(bot, terms, state)

    idle_since = time.time()
    last_commit = time.time()
    retries = {}
    while not _stop:
        if time.time() > deadline:
            print("max runtime reached, exiting cleanly", flush=True)
            commit_offset("at exit")
            return
        if time.time() - last_commit > OFFSET_COMMIT_EVERY:
            commit_offset("while running")
            last_commit = time.time()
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
        offset = process_updates(bot, terms, updates, state, offset, retries)
        if updates:
            idle_since = time.time()
        elif time.time() - idle_since > 300:
            print("alive, polling, no new updates", flush=True)
            idle_since = time.time()
    commit_offset("on stop")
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
    ALIASES.update(load_aliases())
    GERMAN.update(load_german())
    SLICES.update(load_json_data("german_slices.json"))
    VIDEOS.update(load_json_data("german_videos.json"))
    QUIZ.update(load_json_data("german_quiz.json"))
    MENSCHEN_AUDIO.update(load_json_data("menschen_audio.json").get("tracks") or {})
    _ms_lessons = load_json_data("menschen_lessons.json")
    MENSCHEN_LESSONS.update(_ms_lessons.get("lessons") or {})
    MENSCHEN_LEVELS.update(_ms_lessons.get("levels") or {})
    MENSCHEN_ROADMAP.update(load_json_data("menschen_roadmap.json"))
    print("german slices: %d, video lessons: %d" % (
        len(SLICES), sum(len(v) for v in (VIDEOS.get("levels") or {}).values())), flush=True)
    print("aliases: %d" % len(ALIASES), flush=True)
    print("german: %d levels, %d lessons" % (
        len(GERMAN.get("levels") or {}),
        sum(len(v.get("lessons") or []) for v in (GERMAN.get("levels") or {}).values())), flush=True)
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
