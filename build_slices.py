#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""بيقسم كتب الألماني لشرائح درس-درس ويرفعها على قناة التخزين مرة واحدة.

- بيقرا صفحات كل درس من data/german.json.
- بيحوّل رقم الصفحة المطبوع لرقم الصفحة في الـ PDF بإزاحة متأكد منها لكل كتاب
  (اتأكدت بصريًا: صفحة PDF 9 في كورسبوخ A1 = الصفحة المطبوعة 8).
- بيقص الشريحة بـ pypdf، يرفعها للقناة بأسمائها، ويسجّل الـ file_id في
  data/german_slices.json عشان الزرار يبعتها فورًا بعد كده.
"""
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

from pypdf import PdfReader, PdfWriter

HERE = os.path.dirname(os.path.abspath(__file__))
BOOKS = {
    "a1_kb": ("/tmp/books/a1_kb.pdf", 1),
    "a1_ab": ("/tmp/books/a1_ab.pdf", 2),
    "a2_kb": ("/tmp/books/a2_kb.pdf", None),
    "a2_ab": ("/tmp/books/a2_ab.pdf", None),
}
STORAGE_CHANNEL = "-1005673278001"


def token():
    for path in ("/home/sandbox/.vault/moo-988ef5/password",):
        if os.path.exists(path):
            return open(path).read().strip()
    raise SystemExit("no bot token")


def api(method, params=None, files=None):
    tok = token()
    url = "https://api.telegram.org/bot%s/%s" % (tok, method)
    if files:
        boundary = "----MoOSlice"
        body = b""
        for k, v in (params or {}).items():
            body += ("--%s\r\nContent-Disposition: form-data; name=\"%s\"\r\n\r\n%s\r\n"
                     % (boundary, k, v)).encode()
        name, data = files
        body += ("--%s\r\nContent-Disposition: form-data; name=\"document\"; filename=\"%s\"\r\n"
                 "Content-Type: application/pdf\r\n\r\n" % (boundary, name)).encode()
        body += data + ("\r\n--%s--\r\n" % boundary).encode()
        req = urllib.request.Request(url, data=body,
                                     headers={"Content-Type": "multipart/form-data; boundary=" + boundary})
    else:
        req = urllib.request.Request(url, data=urllib.parse.urlencode(params or {}).encode())
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        return json.loads(e.read())


def compress(src_pdf, first_pdf, last_pdf, out_path, dpi=130, quality=72):
    """بيعيد بناء الشريحة من صور الصفحات بجودة معقولة — كتب الأربيتبوخ سكانها
    تقيلة (صفحة توصل 5 ميجا) فالشريحة الأصلية بتعدي حد تليجرام."""
    import pymupdf
    doc = pymupdf.open(src_pdf)
    out = pymupdf.open()
    for i in range(first_pdf - 1, last_pdf):
        page = doc[i]
        pix = page.get_pixmap(dpi=dpi)
        img = pix.tobytes("jpeg", jpg_quality=quality)
        rect = pymupdf.Rect(0, 0, pix.width * 72.0 / dpi, pix.height * 72.0 / dpi)
        newpage = out.new_page(width=rect.width, height=rect.height)
        newpage.insert_image(rect, stream=img)
    out.save(out_path, garbage=4, deflate=True)
    return os.path.getsize(out_path)


def cut(path, first_pdf, last_pdf, out_path):
    reader = PdfReader(path)
    if last_pdf > len(reader.pages):
        raise SystemExit("%s: page %d beyond %d" % (path, last_pdf, len(reader.pages)))
    writer = PdfWriter()
    for i in range(first_pdf - 1, last_pdf):
        writer.add_page(reader.pages[i])
    with open(out_path, "wb") as fh:
        writer.write(fh)
    return os.path.getsize(out_path)


def main(levels):
    german = json.load(open(os.path.join(HERE, "data", "german.json"), encoding="utf-8"))
    slices_path = os.path.join(HERE, "data", "german_slices.json")
    store = json.load(open(slices_path, encoding="utf-8")) if os.path.exists(slices_path) else {}
    out_dir = "/tmp/slices"
    os.makedirs(out_dir, exist_ok=True)

    for level in levels:
        data = german["levels"][level]
        for lesson in data["lessons"]:
            for book, pages_key in (("kb", "kb_pages"), ("ab", "ab_pages")):
                key = "%s_%s" % (level.lower(), book)
                path, offset = BOOKS[key]
                pages = lesson.get(pages_key)
                if not pages or offset is None:
                    continue
                first, last = [int(x) for x in pages.split("-")]
                first_pdf, last_pdf = first + offset, last + offset
                name = "%s_L%02d_%s_p%d-%d.pdf" % (level, lesson["n"], book.upper(), first, last)
                out_path = os.path.join(out_dir, name)
                size = cut(path, first_pdf, last_pdf, out_path)
                if size > 8 * 1024 * 1024:
                    size = compress(path, first_pdf, last_pdf, out_path)
                    print("  compressed to %.1f MB" % (size / 1048576.0), flush=True)
                slot = store.setdefault("%s:%d:%s" % (level, lesson["n"], book), {})
                if slot.get("name") == name and slot.get("file_id"):
                    print("have", name)
                    continue
                res = api("sendDocument", {"chat_id": STORAGE_CHANNEL,
                                           "caption": "%s Lektion %d %s ص %s" % (level, lesson["n"],
                                                                                 book.upper(), pages)},
                          files=(name, open(out_path, "rb").read()))
                if not res.get("ok"):
                    print("UPLOAD FAILED", name, res.get("description"))
                    continue
                doc = res["result"]["document"]
                slot.update({"name": name, "file_id": doc["file_id"], "size": doc["file_size"],
                             "printed_pages": pages, "pdf_pages": [first_pdf, last_pdf],
                             "message_id": res["result"]["message_id"]})
                json.dump(store, open(slices_path, "w"), ensure_ascii=False, indent=1)
                print("uploaded", name, size, "bytes", flush=True)
    print("slices:", len(store))


if __name__ == "__main__":
    main(sys.argv[1:] or ["A1"])
