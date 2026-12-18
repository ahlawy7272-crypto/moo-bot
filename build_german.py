#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""بيبني data/german.json — قسم كورس الألماني في بوت MoO.

المصادر:
- الأرقام اللي في كل درس (صفحات الكورسبوخ والأربيتبوخ ومدى التركات والجلوسار)
  جاية من رسالة الفهرس رقم 571 في جروب «Deutsch Gemeinsam» (5751394927).
- أرقام رسايل الملفات نفسها جاية من جرد الجروب (اسم الملف -> رقم الرسالة)
  المخزّن في data/german_inventory.json.
- تركات A2 لكل فصل جاية من ترانسكريبتات Klett الرسمية لكل فصل
  (Kursbuch/Übungsbuch Kapitel 1-6 و7-12)؛ الأرقام في data/german_a2_audio.json.

السكربت مش بيعمل أي تخمين: أي تراك مش موجود في الجرد بيتشال وبنسجّله في
"missing" عشان البوت يقول للدكتور إنه مش مرفوع.
"""
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")

GROUP = -1005751394927

# ملفات موجودة في الجروب أكتر من مرة: بنستخدم الرسالة الأصلية (زي ما الفهرس 571 بيقول)
CANON = {
    "NWn_A1_Glossar_Deutsch-Arabisch.pdf": 4,
}

# ---- رسالة الفهرس 571: العنوان، صفحات الكورسبوخ والأربيتبوخ، مدى تركات
# الكورسبوخ والأربيتبوخ (رقم المجموعة-رقم التراك)، ورقم فصل الجلوسار.
A1_LESSONS = [
    # n, title, kb_pages, ab_pages, kb_audio (band, first, last), ab_audio (band, first, last), glossar chapter
    (1,  "Guten Tag!",              "8-17",    "6-17",    (1, 1, 13),  (1, 1, 14),  1),
    (2,  "Freunde, Kollegen und ich", "18-27", "18-29",   (1, 14, 20), (1, 15, 27), 2),
    (3,  "In Hamburg",              "28-35",   "30-41",   (1, 21, 40), (1, 28, 43), 3),
    (4,  "Guten Appetit!",          "44-53",   "46-57",   (1, 41, 59), (1, 44, 47), 4),
    (5,  "Alltag und Familie",      "54-63",   "58-69",   (1, 60, 85), (1, 48, 53), 5),
    (6,  "Zeit mit Freunden",       "64-71",   "70-81",   (1, 86, 98), (1, 54, 63), 6),
    (7,  "Arbeitsalltag",           "80-89",   "86-97",   (2, 1, 11),  (2, 1, 11),  7),
    (8,  "Fit und gesund",          "90-99",   "98-109",  (2, 12, 22), (2, 12, 18), 8),
    (9,  "Meine Wohnung",           "100-109", "110-121", (2, 23, 37), (2, 19, 28), 9),
    (10, "Studium und Beruf",       "116-125", "126-137", (2, 38, 45), (2, 29, 36), 10),
    (11, "Die Jacke gefällt mir!",  "126-135", "138-149", (2, 46, 56), (2, 37, 43), 11),
    (12, "Ab in den Urlaub!",       "136-145", "150-161", (2, 57, 62), (2, 44, 57), 12),
]

# ---- A2: عناوين الفصول من بروشور Klett «Lernziele in Netzwerk neu A2»،
# ومدى التركات لكل فصل من ترانسكريبتات Klett. صفحة الكورسبوخ/الأربيتبوخ
# مش متسجّلة للـ A2 (مفيش فهرس زي 571)، فالبوت مابيدّعيش أرقام صفحات.
A2_TITLES = [
    "Und was machst du?", "Nach der Schulzeit", "Immer online?",
    "Große und kleine Gefühle", "Leben in der Stadt", "Arbeitswelten",
    "Ganz schön mobil", "Gelernt ist gelernt!", "Sportlich, sportlich",
    "Zusammen leben", "Wie die Zeit vergeht!", "Gute Unterhaltung!",
]

# صفحات A2 من صفحة المحتويات في الكتابين نفسهم (كورسبوخ ص 6-9، أربيتبوخ ص 5-6).
# الفصل بينتهي قبل صفحة الـ Plattform / Prüfungstraining اللي بعده.
A2_PAGES = [
    # n, kb_pages, ab_pages
    (1,  "8-17",   "6-17"),
    (2,  "18-27",  "18-29"),
    (3,  "28-37",  "30-41"),
    (4,  "44-53",  "46-57"),
    (5,  "54-63",  "58-69"),
    (6,  "64-73",  "70-81"),
    (7,  "80-89",  "86-97"),
    (8,  "90-99",  "98-109"),
    (9,  "100-109","110-121"),
    (10, "116-125","126-137"),
    (11, "126-135","138-149"),
    (12, "136-145","150-161"),
]


def load_inventory():
    with open(os.path.join(DATA, "german_inventory.json"), encoding="utf-8") as fh:
        raw = json.load(fh)
    # المفتاح اسم الملف، والقيمة رقم الرسالة في الجروب
    return {str(k): int(v) for k, v in raw.items()}


def track_ids(inventory, series, band, first, last):
    """أرقام رسايل التركات من أول لآخر، واللي مش موجود بيتسجّل في missing."""
    ids, missing = [], []
    for track in range(first, last + 1):
        name = "NWn_%s_Audio_%d-%03d.mp3" % (series, band, track)
        mid = inventory.get(name)
        if mid is None:
            missing.append(track)
        else:
            ids.append(mid)
    return ids, missing


def find(inventory, name):
    return inventory.get(name)


def build():
    inventory = load_inventory()
    with open(os.path.join(DATA, "german_a2_audio.json"), encoding="utf-8") as fh:
        a2_audio = json.load(fh)

    levels = {}

    # ---------- A1
    a1 = []
    for n, title, kb_pages, ab_pages, kb, ab, glossar in A1_LESSONS:
        kb_ids, kb_missing = track_ids(inventory, "A1_KB", kb[0], kb[1], kb[2])
        ab_ids, ab_missing = track_ids(inventory, "A1_UeB", ab[0], ab[1], ab[2])
        a1.append({
            "n": n,
            "title": title,
            "kb_pages": kb_pages,
            "ab_pages": ab_pages,
            "glossar_chapter": glossar,
            "kb_audio_label": "Kursbuch %d-%03d–%03d" % (kb[0], kb[1], kb[2]),
            "ab_audio_label": "Arbeitsbuch %d-%03d–%03d" % (ab[0], ab[1], ab[2]),
            "kb_audio": kb_ids,
            "ab_audio": ab_ids,
            "kb_audio_missing": kb_missing,
            "ab_audio_missing": ab_missing,
        })
    levels["A1"] = {
        "title": "A1",
        "lessons": a1,
        "kb": find(inventory, "Kursbuch_240927_170158.pdf"),
        "ab": find(inventory, "Netzwerk_Neu_A1__Übungsbuch.pdf"),
        "ab_alt": find(inventory, "Netzwerk Neu A1 - Übungsbuch_240927_170138.pdf"),
        "glossar_ar": CANON.get("NWn_A1_Glossar_Deutsch-Arabisch.pdf") or find(inventory, "NWn_A1_Glossar_Deutsch-Arabisch.pdf"),
        "glossar_en": find(inventory, "NWn_A1_Glossar_Deutsch-Englisch.pdf"),
        "note": "الصفحات ومدى التركات من فهرس الجروب (رسالة 571).",
    }

    # ---------- A2
    a2 = []
    a2_pages = {n: (kb, ab) for n, kb, ab in A2_PAGES}
    for i, title in enumerate(A2_TITLES, 1):
        kbr = a2_audio["kb"].get(str(i))
        abr = a2_audio["ab"].get(str(i))
        kb, kb_missing = track_ids(inventory, "A2_KB", *kbr) if kbr else ([], [])
        ab, ab_missing = track_ids(inventory, "A2_UeB", *abr) if abr else ([], [])
        a2.append({
            "n": i,
            "title": title,
            "kb_pages": a2_pages[i][0],
            "ab_pages": a2_pages[i][1],
            "glossar_chapter": i,
            "kb_audio_label": ("Kursbuch %d-%03d–%03d" % tuple(kbr)) if kbr else None,
            "ab_audio_label": ("Arbeitsbuch %d-%03d–%03d" % tuple(abr)) if abr else None,
            "kb_audio": kb,
            "ab_audio": ab,
            "kb_audio_missing": kb_missing,
            "ab_audio_missing": ab_missing,
        })
    levels["A2"] = {
        "title": "A2",
        "lessons": a2,
        "kb": find(inventory, "Netzwerk neu A2 KB_240927_170654.pdf"),
        "ab": find(inventory, "Netzwerk neu A2 UB_240927_170707.pdf"),
        "glossar_ar": find(inventory, "NWn_A2_Glossar_Arabisch.pdf"),
        "glossar_en": None,
        "note": "عناوين الفصول ومدى تركات الصوت من ملفات Klett الرسمية، والصفحات من صفحة المحتويات في الكتابين.",
    }

    out = {
        "group_id": GROUP,
        "levels_order": ["A1", "A2"],
        "coming_soon": ["B1"],
        "levels": levels,
    }
    path = os.path.join(HERE, "data", "german.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)

    # تقرير سريع
    for lvl, data in levels.items():
        print(lvl, "lessons:", len(data["lessons"]),
              "kb:", data["kb"], "ab:", data["ab"], "glossar:", data["glossar_ar"])
        for lesson in data["lessons"]:
            print("  %2d %-28s kb_audio=%3d ab_audio=%3d missing=%s/%s"
                  % (lesson["n"], lesson["title"], len(lesson["kb_audio"]),
                     len(lesson["ab_audio"]), lesson["kb_audio_missing"],
                     lesson["ab_audio_missing"]))
    print("wrote", path, os.path.getsize(path), "bytes")


if __name__ == "__main__":
    build()
