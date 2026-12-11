"""Tarantula, Ochiai y DStar con desempate aleatorio (1000 sorteos por programa). Fuera de linea."""
import glob, json, os, random, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); sys.path.insert(0, os.path.dirname(HERE))
import analyze_review as ar   # reutiliza spectra() y rank(); al importarlo se recalcula review_stats.json
from tdaa.mutators import statement_lines
RES = ar.RES; DRAWS = 1000
out = {}
for form in ("tarantula", "ochiai", "dstar"):
    t1 = t3 = t5 = rk = 0.0; n = 0
    for f in sorted(glob.glob(os.path.join(RES, "bugs", "*.json"))):
        b = json.load(open(f))
        if not b.get("faulty_lines"):
            continue
        n += 1
        src, base = None, None
        src = ar.q.buggy_source(ar.QUIX, b["bug"])
        cache = json.load(open(os.path.join(RES, "cache", b["bug"] + ".json")))
        base = ar.RunResult.from_json(cache[ar.hashlib.sha1(src.encode()).hexdigest() + "T"])
        lines = statement_lines(src); sp = ar.spectra(base, lines)
        score = {ln: sp[ln][form] for ln in lines}
        rnd = random.Random(7)
        for _ in range(DRAWS):
            sh = list(lines); rnd.shuffle(sh)
            r = min(ar.rank(base, sh, score).index(l) + 1 for l in b["faulty_lines"] if l in lines)
            t1 += r <= 1; t3 += r <= 3; t5 += r <= 5; rk += r
    out[form] = {"top1": round(t1 / DRAWS, 2), "top3": round(t3 / DRAWS, 2), "top5": round(t5 / DRAWS, 2), "mean_rank": round(rk / DRAWS / n, 2)}
d = json.load(open(os.path.join(RES, "tiebreak_stats.json"))); d["formulas_random_tiebreak"] = out
json.dump(d, open(os.path.join(RES, "tiebreak_stats.json"), "w"), indent=1, ensure_ascii=False)
print(out)
