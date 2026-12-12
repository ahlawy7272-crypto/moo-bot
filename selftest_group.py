#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""اختبار حي للرد على المنشن — بيشتغل على تليجرام الحقيقي.

بياخد شات واحد (قناة التخزين مثلًا، مش جروب الدكتور):
بيبعت رسالة بشكل عضو بينادي البوت، بيمرّرها على نفس كود الرد،
وبيتأكد إن الرد (والملف) وصلوا فعلًا. في الآخر بيمسح رسايله.

  TELEGRAM_BOT_TOKEN=... python3 selftest_group.py --chat -1005673278001
  python3 selftest_group.py --chat -1005673278001 --token-file /path/to/token
"""
import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bot as B


class CountingBot(B.Bot):
    """نفس البوت، بس بيسجّل كل نداء عشان الاختبار يعرف اللي اتبعت."""

    def __init__(self, token):
        super().__init__(token)
        self.calls = []

    def call(self, method, params=None, timeout=35):
        result = super().call(method, params, timeout)
        self.calls.append((method, params or {}, result))
        return result


def group_update(chat_id, text, sender=111, reply_to=None):
    msg = {
        "message_id": int(time.time()) % 100000,
        "date": int(time.time()),
        "chat": {"id": chat_id, "type": "supergroup", "title": "selftest"},
        "from": {"id": sender, "is_bot": False, "first_name": "member"},
        "text": text,
    }
    if reply_to is not None:
        msg["reply_to_message"] = reply_to
    return {"update_id": 1, "message": msg}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--chat", required=True, type=int, help="chat id (قناة التخزين مثلًا)")
    ap.add_argument("--token-file", help="ملف فيه التوكن، بدل متغير البيئة")
    ap.add_argument("--keep", action="store_true", help="سيب رسايل الاختبار في الشات")
    args = ap.parse_args()

    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if args.token_file:
        with open(args.token_file, "r", encoding="utf-8") as fh:
            token = fh.read().strip()
    if not token:
        print("FAIL: مفيش توكن (TELEGRAM_BOT_TOKEN أو --token-file)")
        return 2

    terms = B.load_data()
    B.ALIASES.update(B.load_aliases())
    bot = CountingBot(token)
    me = bot.call("getMe")
    bot.username = me.get("username", "")
    bot.id = me.get("id", 0)
    print("bot: @%s (id %s) · aliases %d" % (bot.username, bot.id, len(B.ALIASES)))
    print("chat:", args.chat)

    made = []
    results = []

    def remember():
        for method, params, result in bot.calls:
            if isinstance(result, dict) and result.get("message_id"):
                made.append(result["message_id"])

    def check(label, ok, detail=""):
        results.append((label, ok))
        print(("  ok   " if ok else "  FAIL ") + label + ((" — " + detail) if detail else ""))

    # 1) رسالة بشكل عضو بينادي البوت، وبعدها نفس الكود بيرد عليها
    member_text = "يا MoO التهاب رئوي"
    posted = bot.send(args.chat, "🧪 " + member_text)
    remember()
    print("  member-style message id:", posted.get("message_id"))

    bot.calls.clear()
    upd = group_update(args.chat, member_text)
    B.handle_update(bot, terms, upd, {})
    remember()
    sent = [(m, p, r) for m, p, r in bot.calls if m in ("sendMessage", "sendDocument")]
    check("mention gets a reply", bool(sent),
          "%d رسالة اتبعتت: %s" % (len(sent), ", ".join(m for m, _, _ in sent)))
    check("the reply carries the file itself",
          any(m == "sendDocument" for m, _, _ in sent))
    check("the reply is threaded on the member's message",
          bool(sent) and all(p.get("reply_to_message_id") == upd["message"]["message_id"]
                             for _, p, _ in sent))
    for method, params, _ in sent:
        if method == "sendDocument":
            print("  document caption:", (params.get("caption") or "").splitlines()[0])
        else:
            print("  text:", (params.get("text") or "").replace("\n", " / ")[:160])

    # 2) رسالة عادية في الجروب من غير منشن: ممنوع أي رد
    bot.calls.clear()
    B.handle_update(bot, terms, group_update(args.chat, "الملفات فين يا جماعة؟"), {})
    check("a group message without a mention gets no reply", bot.calls == [])

    # 3) رد على رسالة من البوت
    bot.calls.clear()
    reply_to = {"message_id": posted.get("message_id"), "text": "يا MoO التهاب رئوي",
                "from": {"id": bot.id, "is_bot": True}}
    B.handle_update(bot, terms, group_update(args.chat, "اطفال", reply_to=reply_to), {})
    remember()
    check("a reply to the bot gets an answer",
          any(m in ("sendMessage", "sendDocument") for m, _, _ in bot.calls))

    # 4) منشن من غير كلمة: رسالة تعريفية قصيرة
    bot.calls.clear()
    B.handle_update(bot, terms, group_update(args.chat, "@" + bot.username), {})
    remember()
    texts = [p.get("text") or "" for m, p, _ in bot.calls if m == "sendMessage"]
    check("a bare mention gets the short intro", bool(texts))
    if texts:
        print("  intro:", texts[0].replace("\n", " / "))

    # 5) النداء بالاسم التاني
    bot.calls.clear()
    B.handle_update(bot, terms, group_update(args.chat, "انستينكت التهاب رئوي"), {})
    remember()
    check("the other name (انستينكت) gets the file too",
          any(m == "sendDocument" for m, _, _ in bot.calls))

    # 6) كلام عادي فيه اسم المرض بس: ممنوع أي رد
    bot.calls.clear()
    B.handle_update(bot, terms, group_update(args.chat, "الالتهاب الرئوي في المحاضرة الرابعة"), {})
    check("chatter with no name and no mention gets no reply", bot.calls == [])

    if args.keep:
        print("\nرسايل الاختبار سايبها في الشات:", made)
    else:
        deleted = 0
        for mid in made:
            try:
                bot.call("deleteMessage", {"chat_id": args.chat, "message_id": mid})
                deleted += 1
            except B.ApiError as exc:
                print("  cleanup: message %s: %s" % (mid, exc))
        print("\nاتمسح %d/%d رسالة اختبار" % (deleted, len(made)))

    failed = [label for label, ok in results if not ok]
    print("\n%d/%d ok" % (len(results) - len(failed), len(results)))
    if failed:
        print("FAILED:", failed)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
