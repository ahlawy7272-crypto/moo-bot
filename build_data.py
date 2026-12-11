import json, os, re, sys
src = json.load(open('data/moo_data.json'))
# file_id من الرفع على قناة التخزين (بيتولّد بـ upload_fileids.py).
# لو مفيش file_id (فيديوهات أو ملفات فشلت) الملف بيفضل لينك زي الأول.
fids = {}
if os.path.exists('data/moo_fileids.json'):
    fids = json.load(open('data/moo_fileids.json'))
terms = {}
for t in ['2','3','4','5','6']:
    if t not in src:
        terms[t] = {"coming_soon": True, "subjects": []}
        continue
    files = src[t]['files']
    groups, order = {}, []
    for f in files:
        s = f['subject']
        if s not in groups:
            groups[s] = []
            order.append(s)
        entry = {"id": f['id'], "name": f['name'], "size": f['size'], "type": f['type']}
        meta = fids.get(str(f['id'])) or {}
        if meta.get('file_id') and meta.get('delivery') != 'link_only':
            entry['file_id'] = meta['file_id']
        groups[s].append(entry)
    # preferred order = declared subjects list order, then leftovers
    declared = [s for s in src[t]['subjects'] if s in groups]
    final = declared + [s for s in order if s not in declared]
    terms[t] = {"coming_soon": False,
                "subjects": [{"name": s, "files": groups[s]} for s in final]}

# sanity
ids = []
for t, v in terms.items():
    for s in v['subjects']:
        for f in s['files']:
            ids.append(f['id'])
print('terms:', list(terms))
print('files:', len(ids), 'unique:', len(set(ids)))
for t in terms:
    print(t, 'subjects:', len(terms[t]['subjects']), 'files:', sum(len(s['files']) for s in terms[t]['subjects']))
print('max subject name len:', max(len(s['name']) for t in terms for s in terms[t]['subjects']))
print('max file name len:', max(len(f['name']) for t in terms for s in terms[t]['subjects'] for f in s['files']))
json.dump({"terms": terms}, open('data.json','w'), ensure_ascii=False, separators=(',',':'))
with_fid = sum(1 for t in terms.values() for s in t['subjects'] for f in s['files'] if f.get('file_id'))
print('files with file_id:', with_fid, 'link-only:', len(ids) - with_fid)
print('data.json bytes:', len(open('data.json','rb').read()))
