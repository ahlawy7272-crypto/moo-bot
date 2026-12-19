# -*- coding: utf-8 -*-
"""اختبار قسم الألماني من غير شبكة: الشاشات وكل زرار وكل نسخة ملف."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bot as B

terms = B.load_data()
B.GERMAN.update(B.load_german())
B.SEND_PAUSE = 0
B.SLICES.update(B.load_json_data("german_slices.json"))
B.VIDEOS.update(B.load_json_data("german_videos.json"))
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
    def __init__(self, status="member"):
        self.status = status
        self.sent = []
        self.copied = []
        self.docs = []
        self.answered = []

    def send(self, chat_id, text, keyboard=None, reply_to=None):
        self.sent.append((text, keyboard))

    def copy(self, chat_id, from_chat_id, message_id):
        self.copied.append((from_chat_id, message_id))

    def send_document(self, chat_id, file_id, caption, reply_to=None):
        self.docs.append((file_id, caption))

    def call(self, method, params=None, timeout=35):
        if method == "getChatMember":
            if self.status == "error":
                raise B.ApiError(400, "membership unavailable")
            assert params == {"chat_id": B.GERMAN["group_id"], "user_id": 1}
            return {"status": self.status}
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
                    assert kind in ("sk", "sa", "wk", "wa", "g", "ge", "ka", "aa", "v"), cd

for level in B.GERMAN["levels_order"]:
    data = B.GERMAN["levels"][level]
    for lesson in data["lessons"]:
        for kind in ("sk", "sa", "kb", "ab", "wk", "wa", "g", "ge", "ka", "aa", "v"):
            bot = FakeBot()
            B.deliver_german(bot, 1, level, lesson["n"], kind)
            book = "kb" if kind in ("sk", "kb", "wk") else "ab"
            if kind in ("sk", "sa", "kb", "ab"):
                slice_id = B.lesson_slice(level, lesson["n"], book)
                if slice_id:
                    assert bot.docs and bot.docs[0][0] == slice_id, (level, lesson["n"], kind, bot.docs)
                else:
                    assert not bot.copied and not bot.docs and "لسه مش متاحة" in bot.sent[-1][0], (level, lesson["n"], kind)
            if kind in ("wk", "wa"):
                assert bot.copied == [(B.GERMAN["group_id"], data[book])], (level, lesson["n"], kind, bot.copied)
            if kind in ("g", "ge"):
                mid = data.get("glossar_ar" if kind == "g" else "glossar_en")
                if mid:
                    assert bot.copied == [(B.GERMAN["group_id"], mid)], (level, lesson["n"], kind, bot.copied)
            if kind in ("ka", "aa"):
                ids = lesson["kb_audio" if kind == "ka" else "ab_audio"]
                assert [m for _, m in bot.copied] == ids, (level, lesson["n"], kind)
                if ids:
                    assert bot.sent, (level, lesson["n"], kind)
            if kind == "v":
                vids = B.lesson_videos(level, lesson["n"])
                if vids:
                    rows = bot.sent[-1][1]
                    urls = [b.get("url") for r in rows for b in r if b.get("url")]
                    assert urls == [v["url"] for v in vids], (level, lesson["n"], urls)
                else:
                    assert bot.sent and not bot.docs, (level, lesson["n"])

ids = set()
for level, data in B.GERMAN["levels"].items():
    for key in ("kb", "ab", "glossar_ar", "glossar_en"):
        if data.get(key):
            ids.add(data[key])
    for lesson in data["lessons"]:
        ids.update(lesson["kb_audio"])
        ids.update(lesson["ab_audio"])
bad = [i for i in ids if not (1 <= i <= 700)]
if bad:
    problems.append("message ids out of range: %s" % bad)
print("\nmessage ids used:", len(ids), "range", min(ids), "-", max(ids))

bot = FakeBot()
B.handle_update(bot, terms, {"callback_query": {"from": {"id": 1}, "id": "1", "data": "de",
                                               "message": {"chat": {"id": 1, "type": "private"},
                                                           "message_id": 5}}}, {})
assert bot.sent and "كورس الألماني" in bot.sent[-1][0], bot.sent

# أول شاشة في الألماني: اختيار المدرّس (الطوخي / ناصر)
teacher_kb = bot.sent[-1][1]
labels = [r[0]["text"] for r in teacher_kb]
assert any("الطوخي" in t and "Netzwerk" in t for t in labels), labels
assert any("ناصر" in t and "Menschen" in t for t in labels), labels
cbs = [r[0]["callback_data"] for r in teacher_kb if "callback_data" in r[0]]
assert "de:nz" in cbs and "de:ms" in cbs, cbs

# هير الطوخي -> شاشة مستويات Netzwerk زي الأول
bot = FakeBot()
B.handle_update(bot, terms, {"callback_query": {"from": {"id": 1}, "id": "3", "data": "de:nz",
                                               "message": {"chat": {"id": 1, "type": "private"},
                                                           "message_id": 5}}}, {})
assert bot.sent and "اختار المستوى" in bot.sent[-1][0], bot.sent[-1][0]

# هير ناصر -> قسم Menschen، ومفيش أي دمج مع Netzwerk
bot = FakeBot()
B.handle_update(bot, terms, {"callback_query": {"from": {"id": 1}, "id": "4", "data": "de:ms",
                                               "message": {"chat": {"id": 1, "type": "private"},
                                                           "message_id": 5}}}, {})
assert bot.sent and "Menschen" in bot.sent[-1][0], bot.sent[-1][0]
ms_text, ms_kb = bot.sent[-1]
assert "Netzwerk neu" not in " ".join(r[0].get("text", "") for r in ms_kb), ms_kb
assert all("url" in r[0] or r[0].get("callback_data") in ("de", "dmv:A1", "dmv:A2") for r in ms_kb), ms_kb

# نفس القسم القديم بالكولباك القديم dgn لسه شغال
bot = FakeBot()
B.handle_update(bot, terms, {"callback_query": {"from": {"id": 1}, "id": "5", "data": "dgn",
                                               "message": {"chat": {"id": 1, "type": "private"},
                                                           "message_id": 5}}}, {})
assert bot.sent and "Menschen" in bot.sent[-1][0], bot.sent[-1][0]

bot = FakeBot()
B.handle_update(bot, terms, {"callback_query": {"from": {"id": 1}, "id": "2", "data": "dg:A1:1:kb",
                                               "message": {"chat": {"id": 1, "type": "private"},
                                                           "message_id": 5}}}, {})
assert not bot.copied and bot.docs[0][0] == B.lesson_slice("A1", 1, "kb")
assert bot.answered, "callback not answered"

# درس مش عنده صوتيات: لازم يقول كده بصراحة وميبعتش حاجة
no_audio = None
for level in B.GERMAN["levels_order"]:
    for lesson in B.GERMAN["levels"][level]["lessons"]:
        if not lesson["kb_audio"]:
            no_audio = (level, lesson["n"]); break
    if no_audio: break
if no_audio:
    bot = FakeBot()
    B.handle_update(bot, terms, {"callback_query": {"from": {"id": 1}, "id": "3", "data": "dg:%s:%d:ka" % no_audio,
                                                   "message": {"chat": {"id": 1, "type": "private"},
                                                               "message_id": 5}}}, {})
    assert not bot.copied and bot.sent, (no_audio, bot.sent)
    assert "مش مرفوعة" in bot.sent[-1][0], bot.sent[-1][0]
else:
    print("every lesson has Kursbuch audio now")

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
            B.handle_update(b, terms, {"callback_query": {"from": {"id": 1}, "id": "x", "data": cd,
                                                         "message": {"chat": {"id": 1, "type": "private"},
                                                                     "message_id": 5}}}, {})
            if not b.answered:
                problems.append("callback %r was not answered" % cd)
            for ans in b.answered:
                if ans.get("text") == "حصل خطأ بسيط، جرّب تاني.":
                    problems.append("callback %r crashed" % cd)
            if cd.startswith("dg:") and not b.copied and not b.sent and not b.docs:
                problems.append("callback %r sent nothing" % cd)
print("callbacks exercised:", len(seen))

lesson_text, lesson_buttons = B.view_de_lesson("A1", 1)
for page_range in ("8-17", "6-17"):
    isolated = "\u2066%s\u2069" % page_range
    assert isolated in lesson_text
    assert any(isolated in btn["text"] for row in lesson_buttons for btn in row)

class FailedSliceBot(FakeBot):
    def send_document(self, chat_id, file_id, caption, reply_to=None):
        raise B.ApiError(400, "test slice send failure")

for cd in ("sk", "sa", "kb", "ab"):
    b = FailedSliceBot()
    B.handle_update(b, terms, {"callback_query": {
        "id": "failed", "from": {"id": 1}, "data": "dg:A1:1:" + cd,
        "message": {"message_id": 5, "chat": {"id": 1, "type": "private"}},
    }}, {})
    assert not b.copied and not b.docs and "مقدرتش أبعت صفحات الدرس" in b.sent[-1][0]

for n in range(1, 13):
    text, buttons = B.view_de_lesson("A2", n)
    actions = {btn.get("callback_data", "").split(":")[-1] for row in buttons for btn in row}
    if not any(B.lesson_slice("A2", n, k) for k in ("kb", "ab")):
        assert "صفحات الدرس لوحدها لسه مش متاحة" in text
        assert not actions.intersection({"sk", "sa"})
    assert {"wk", "wa"} <= actions

for status in ("left", "kicked", "restricted", "error"):
    for cd in ("de", "soon", "dl:A1:0", "dn:A1:1", "dg:A1:1:sk", "dg:A1:1:kb", "dg:A1:1:ka", "dg:A1:1:wk", "dg:A2:1:wa"):
        b = FakeBot(status)
        B.handle_update(b, terms, {"callback_query": {
            "id": "denied", "from": {"id": 1}, "data": cd,
            "message": {"message_id": 5, "chat": {"id": 1, "type": "private"}},
        }}, {})
        assert not (b.sent or b.copied or b.docs), (status, cd)
        assert b.answered[0]["show_alert"] is True, (status, cd)


# صوتيات Menschen A1.1 الدرس الأول: 15 ملف منفصل، مفيش ZIP
import json as _json
_ms = _json.load(open('data/menschen_audio.json', encoding='utf-8'))["tracks"]
B.MENSCHEN_AUDIO.update(_ms)
assert len([k for k in _ms if k.startswith("A1.1:L1:")]) == 15, len(_ms)
assert len(_ms) == 137, len(_ms)
assert all(not v["name"].endswith(".zip") for v in _ms.values()), "no zip allowed"
assert all(v.get("file_id") for v in _ms.values()), "every track has a file_id"
_at, _ak = B.view_ms_audio("A1.1:L1")
assert "9 تراك" in _at and "6 تراك" in _at, _at
_msf = [r[0]["callback_data"] for r in _ak if r[0].get("callback_data", "").startswith("msf:")]
assert len(_msf) == 15 and len(set(_msf)) == 15, _msf
_lt, _lk = B.view_de_extra()
assert not any("صوتيات الدرس الأول" in r[0].get("text", "") for r in _lk), "no per-lesson audio rows on the landing"


# فيديوهات الشرح درس درس: 24 لكل مستوى، لينكات حقيقية، ومفيش B1
_vt, _vk = B.view_de_ms_videos("A1")
assert "24" in _vt, _vt
_vids = [r[0] for r in _vk if "url" in r[0]]
assert len(_vids) == 24, len(_vids)
assert all("youtube.com/watch?v=" in b["url"] for b in _vids), _vids[:2]
assert [int(b["text"].split()[2]) for b in _vids] == list(range(1, 25)), "lesson order"
_lt2, _lk2 = B.view_de_extra()
_cb2 = [r[0].get("callback_data") for r in _lk2 if "callback_data" in r[0]]
assert not any(str(c).startswith("dmv:") for c in _cb2), _cb2
_urls2 = [r[0].get("url") for r in _lk2 if r[0].get("url")]
assert len(_urls2) == 1 and "youtube.com" in _urls2[0], _urls2
assert "dmv:B1" not in _cb2, _cb2


# الدروس: هير ناصر > A1 > Lektion، وكل ليكسيون شاشة واحدة (فيديو + ملفات + صوتيات)
import json as _j2
_md = _j2.load(open('data/menschen_lessons.json', encoding='utf-8'))
_ml = _md["lessons"]
B.MENSCHEN_LESSONS.update(_ml)
B.MENSCHEN_LEVELS.update(_md["levels"])
assert len(_ml) == 24, len(_ml)
assert _md["levels"]["A1.1"]["lessons"] == list(range(1, 13))
for _k, _v in _ml.items():
    for _b in ("kb", "ab"):
        assert _v[_b].get("file_id"), (_k, _b)

_lt3, _lk3 = B.view_ms_lesson("A1.1", "1")
assert "9-12" in _lt3 and "6-11" in _lt3, _lt3
_msd = [r[0]["callback_data"] for r in _lk3 if r[0].get("callback_data", "").startswith("msd:")]
assert _msd == ["msd:A1.1:1:kb", "msd:A1.1:1:ab"], _msd
_urls = [r[0].get("url") for r in _lk3 if r[0].get("url")]
assert _urls and "youtube.com/watch?v=" in _urls[0], _urls
assert any(r[0].get("callback_data") == "msa:A1.1:L1" for r in _lk3), "L1 audio button"
check("msl:A1.1:1", _lt3, _lk3)

_lt8, _lk8 = B.view_ms_lesson("A1.1", "2")
assert any(r[0].get("callback_data") == "msa:A1.1:L2" for r in _lk8), "L2 audio button"
assert len([r for r in _lk8 if r[0].get("callback_data", "").startswith("msd:")]) == 2, _lk8
_at2, _ak2 = B.view_ms_audio("A1.1:L2")
assert u"6 تراك" in _at2, _at2
_lbl = [b["text"] for r in _ak2 for b in r if b.get("callback_data", "").startswith("msf:")]
assert len([x for x in _lbl if u"Lektion 2 · Übung" in x]) == 6, _lbl
assert any(u"AB · Track" in x for x in _lbl), _lbl
_at3, _ak3 = B.view_ms_audio("A1.2:L19")
assert len([1 for r in _ak3 for b in r if b.get("callback_data", "").startswith("msf:")]) >= 7

_lt7, _lk7 = B.view_ms_lesson("A1.1", "7")
assert u"ناقصة" in _lt7, _lt7
_lt11, _lk11 = B.view_ms_lesson("A1.1", "11")
assert u"87" in _lt11, _lt11

_lt6, _lk6 = B.view_ms_level("A1.1")
_rows6 = [r[0]["callback_data"] for r in _lk6 if r[0].get("callback_data", "").startswith("msl:")]
assert _rows6 == ["msl:A1.1:%d" % n for n in range(1, 13)], _rows6
check("dms:A1.1", _lt6, _lk6)

_lt5, _lk5 = B.view_de_extra()
_cb5 = [r[0].get("callback_data") for r in _lk5 if r[0].get("callback_data")]
assert "dms:A1.1" in _cb5 and "dms:A2" in _cb5, _cb5
assert not any(c.startswith("msl:") for c in _cb5), "no per-lesson rows on the landing"
assert not any(c.startswith("dmv:") for c in _cb5), "no video rows on the landing"
_lt_a2, _lk_a2 = B.view_ms_level("A2")
_a2rows = [r[0]["callback_data"] for r in _lk_a2 if r[0].get("callback_data", "").startswith("msl:")]
assert _a2rows == ["msl:A2:%d" % n for n in range(1, 25)], _a2rows[:3]
_lt_a2l, _lk_a2l = B.view_ms_lesson("A2", "13")
assert u"فيديو الشرح" in _lt_a2l, _lt_a2l
assert not any(str(r[0].get("callback_data", "")).startswith("msd:") for r in _lk_a2l), "no PDF buttons for A2"
check("dms:A2", _lt_a2, _lk_a2)
check("dgn", _lt5, _lk5)

# ملف مش متأكد = مفيش زرار تحميل، ومش بيتعدّ جاهز
_unv = _j2.loads(_j2.dumps(_ml))
_unv["A1.1:3"]["ab"]["verified"] = False
B.MENSCHEN_LESSONS["A1.1:3"] = _unv["A1.1:3"]
_ltu, _lku = B.view_ms_lesson("A1.1", "3")
_cbu = [r[0].get("callback_data", "") for r in _lku]
assert "msd:A1.1:3:ab" not in _cbu, _cbu
assert "msd:A1.1:3:kb" in _cbu, _cbu
assert u"لسه بيتأكد" in _ltu, _ltu
assert B.deliver_ms_lesson_file(FakeBot(), 1, "A1.1:3", "ab") is False
B.MENSCHEN_LESSONS["A1.1:3"] = _ml["A1.1:3"]
_ltr, _lkr = B.view_ms_lesson("A1.1", "4")
assert u"25-28" in _ltr and u"30-35" in _ltr, _ltr
_ltv, _lkv = B.view_ms_lesson("A1.1", "11")
assert u"87" in _ltv and u"ناقصة" in _ltv, _ltv
_lts, _lks = B.view_ms_lesson("A1.1", "7")
assert u"56" in _lts, _lts

# A1.2: نفس الفحص، 12 ليكسيون (13-24)، مفيش صفحة ناقصة
assert _md["levels"]["A1.2"]["lessons"] == list(range(13, 25))
_lt12, _lk12 = B.view_ms_level("A1.2")
_rows12 = [r[0]["callback_data"] for r in _lk12 if r[0].get("callback_data", "").startswith("msl:")]
assert _rows12 == ["msl:A1.2:%d" % n for n in range(13, 25)], _rows12
_l19, _k19 = B.view_ms_lesson("A1.2", "19")
assert u"41-44" in _l19 and u"54-59" in _l19, _l19
assert u"ناقصة" not in _l19, _l19
_l24, _k24 = B.view_ms_lesson("A1.2", "24")
assert u"65-68" in _l24 and u"90-95" in _l24, _l24
_cb12 = [r[0].get("callback_data") for r in _k24 if r[0].get("callback_data")]
assert "msd:A1.2:24:kb" in _cb12 and "msd:A1.2:24:ab" in _cb12, _cb12
_lt5b, _lk5b = B.view_de_extra()
_cb5b = [r[0].get("callback_data") for r in _lk5b if r[0].get("callback_data")]
assert "dms:A1.1" in _cb5b and "dms:A1.2" in _cb5b, _cb5b
check("dms:A1.2", _lt12, _lk12)

# خطة دراسة A1: أصلها لـ Frau Hend، منسوبة، ومفيش فيها أرقام من عندنا
B.MENSCHEN_ROADMAP.update(_j2.load(open('data/menschen_roadmap.json', encoding='utf-8')))
_rt, _rk = B.view_ms_roadmap("A1.1")
assert u"Frau Hend" in _rt, _rt
assert u"مش ملفها" in _rt, _rt
_urls_r = [b.get("url") for r in _rk for b in r if b.get("url")]
assert "https://deutsch-mit-hend.com" in _urls_r, _urls_r
assert "https://t.me/frauhendkanal" in _urls_r, _urls_r
assert u"الأحد" in _rt and u"الدروس ١٣–١٦" in _rt, _rt
check("msr:A1.1", _rt, _rk)
_lvl_r, _kb_r = B.view_ms_level("A1.1")
assert any(b.get("callback_data") == "msr:A1.1" for r in _kb_r for b in r), _kb_r

print("\nPROBLEMS:", problems or "none")
sys.exit(1 if problems else 0)
