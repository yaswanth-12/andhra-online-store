"""Product search that forgives spelling.

Customers spell Telugu names in many ways (pootharekulu, putharekulu,
potharekulu) and make ordinary typos. The catalogue is small (hundreds of
products, not millions), so the whole search index fits in memory and the
same code runs on SQLite and PostgreSQL. Matching works in layers, strongest
first:

1. exact word or word prefix ("avak" finds Avakaya),
2. the same word after folding spelling variants (oo/u/o, th/t, ee/i,
   doubled letters...), so transliteration differences match,
3. fuzzy similarity (trigrams and edit similarity) for typos.

Name and the product's "Other names and spellings" weigh most, then category
and dietary tags, then descriptions and ingredients. Every query word must
match something; if nothing matches that way, products matching any word are
returned instead. The index is cached and rebuilt when products, categories or
tags change.
"""
import re
import unicodedata
from difflib import SequenceMatcher

from django.core.cache import cache
from django.db.models.signals import m2m_changed, post_delete, post_save

CACHE_KEY = "catalog-search-index-v1"
WEIGHTS = {"name": 10.0, "alias": 9.0, "category": 4.0, "tag": 3.0, "text": 1.0}
STOP = {"and", "the", "of", "a", "an", "for", "with", "in", "kg", "g", "gm", "ml", "pack", "packet"}

# Spelling variants common in Telugu transliteration, applied in order.
_FOLDS = [
    (r"ph", "f"), (r"(?<=[bcdgjkpt])h", ""), (r"sh", "s"), (r"z", "j"), (r"w", "v"), (r"q", "k"),
    (r"ck", "k"), (r"c(?=[eiy])", "s"), (r"c", "k"), (r"x", "ks"),
    (r"aa+", "a"), (r"ee+|ii+|y(?=[^aeiou]|$)", "i"), (r"oo+|uu+|ou|o", "u"), (r"ai", "e"), (r"ei", "i"),
    (r"(.)\1+", r"\1"),
]
_FOLDS = [(re.compile(a), b) for a, b in _FOLDS]


def normalize(text):
    text = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def words(text):
    return [w for w in normalize(text).split() if w and w not in STOP]


def fold(word):
    """Spelling-variant key: potharekulu, pootharekulu and putharekulu share 'putarekulu'."""
    for pat, rep in _FOLDS:
        word = pat.sub(rep, word)
    return word


def _grams(w):
    w = f"  {w} "
    return {w[i:i + 3] for i in range(len(w) - 2)}


def similarity(a, b):
    """0..1. Mix of trigram overlap and edit similarity, on folded words."""
    if a == b:
        return 1.0
    ga, gb = _grams(a), _grams(b)
    tri = len(ga & gb) / len(ga | gb) if ga and gb else 0.0
    return max(tri, SequenceMatcher(None, a, b).ratio())


# ------------------------------------------------------------------ index
def _build():
    from .models import Product

    docs = []
    for p in Product.objects.visible().select_related("category").prefetch_related("dietary_tags"):
        fields = {
            "name": words(p.name),
            "alias": words(p.search_terms.replace(",", " ")) if p.search_terms else [],
            "category": words(p.category.name),
            "tag": [w for t in p.dietary_tags.all() for w in words(t.name)],
            "text": words(" ".join([p.short_description, p.ingredients])),
        }
        terms = {}
        for field, ws in fields.items():
            for w in ws:
                key = (w, fold(w))
                if WEIGHTS[field] > terms.get(key, 0):
                    terms[key] = WEIGHTS[field]
        aliases = [" ".join(words(a)) for a in (p.search_terms or "").split(",") if words(a)]
        docs.append({"id": p.id, "name": p.name, "slug": p.slug, "category_id": p.category_id,
                     "phrase": " ".join(fields["name"]), "aliases": aliases, "terms": terms})
    return docs


def index():
    docs = cache.get(CACHE_KEY)
    if docs is None:
        docs = _build()
        cache.set(CACHE_KEY, docs, 60 * 30)
    return docs


def clear_index(**kwargs):
    cache.delete(CACHE_KEY)


def vocabulary():
    """Words worth suggesting in "Did you mean": product names, other names and categories."""
    vocab = {}
    for d in index():
        for (w, f), weight in d["terms"].items():
            if weight >= WEIGHTS["category"] and len(w) > 2:
                vocab.setdefault(w, f)
    return vocab


# ------------------------------------------------------------------ matching
def _word_score(qw, qf, w, f, prefix):
    """How well one query word matches one indexed word (0..1)."""
    if qw == w:
        return 1.0
    if prefix and len(qw) >= 2 and w.startswith(qw):
        return 0.92
    if qf == f:
        return 0.9
    if prefix and len(qf) >= 3 and f.startswith(qf):
        return 0.85
    if len(qw) < 4:
        return 0.0
    sim = similarity(qf, f)
    if sim >= 0.72:
        return 0.75 * sim
    if prefix and len(qf) >= 4 and len(f) > len(qf):
        sim = similarity(qf, f[:len(qf)])
        if sim >= 0.8:
            return 0.6 * sim
    return 0.0


def score_products(query, prefix_last=False):
    """{product_id: score} for a query. Every word must match, unless nothing does."""
    qws = words(query)
    if not qws:
        return {}, False
    docs = index()
    phrase = " ".join(qws)
    strict, loose = {}, {}
    for d in docs:
        total, matched = 0.0, 0
        for i, qw in enumerate(qws):
            qf = fold(qw)
            prefix = prefix_last and i == len(qws) - 1 or len(qw) >= 3
            best = 0.0
            for (w, f), weight in d["terms"].items():
                s = _word_score(qw, qf, w, f, prefix)
                if s:
                    best = max(best, s * weight)
            if best:
                matched += 1
                total += best
        if not matched:
            continue
        if phrase == d["phrase"] or phrase in d.get("aliases", []):
            total += 8  # the query is exactly this product's name or one of its other names
        elif phrase in d["phrase"] or any(phrase in a for a in d.get("aliases", [])):
            total += 4
        if matched == len(qws):
            strict[d["id"]] = total
        else:
            loose[d["id"]] = total * matched / len(qws)
    return (strict, False) if strict else (loose, bool(loose))


def did_you_mean(query):
    """A corrected query built from catalogue words, or "" when the query already looks right."""
    vocab = vocabulary()
    if not vocab:
        return ""
    out, changed = [], False
    for qw in words(query):
        if qw in vocab:
            out.append(qw)
            continue
        qf = fold(qw)
        best, best_s = None, 0.0
        for w, f in vocab.items():
            s = 1.0 if f == qf else similarity(qf, f)
            if s > best_s or (s == best_s and best and len(w) < len(best)):
                best, best_s = w, s
        if best and best_s >= 0.72 and best != qw:
            out.append(best)
            changed = True
        else:
            out.append(qw)
    return " ".join(out) if changed else ""


def exact_ids(query):
    """Products whose text contains every query word as typed (the old behaviour), for "search instead"."""
    qws = words(query)
    hits = set()
    for d in index():
        all_words = {w for (w, _f) in d["terms"]}
        if all(any(w.startswith(q) for w in all_words) for q in qws):
            hits.add(d["id"])
    return hits


def search(query, prefix_last=False):
    """Ranked product ids, plus a spelling suggestion when the match was not exact.

    Returns (ids_in_rank_order, scores, suggestion)."""
    scores, _partial = score_products(query, prefix_last=prefix_last)
    if scores:
        # Drop weak side matches (an ingredient that looks a bit like the word) when strong ones exist.
        top = max(scores.values())
        scores = {i: v for i, v in scores.items() if v >= top * 0.4}
    ranked = sorted(scores, key=lambda i: -scores[i])
    suggestion = ""
    if not exact_ids(query):
        suggestion = did_you_mean(query)
    return ranked, scores, suggestion


def categories_matching(query):
    from .models import Category

    qws = words(query)
    if not qws:
        return []
    out = []
    for c in Category.objects.all():
        cws = [(w, fold(w)) for w in words(c.name)]
        if all(any(_word_score(q, fold(q), w, f, True) for w, f in cws) for q in qws):
            out.append(c)
    return out


# Keep the index fresh.
def connect_signals():
    from .models import Category, DietaryTag, Product

    for model in (Product, Category, DietaryTag):
        post_save.connect(clear_index, sender=model, dispatch_uid=f"search-save-{model.__name__}")
        post_delete.connect(clear_index, sender=model, dispatch_uid=f"search-del-{model.__name__}")
    m2m_changed.connect(clear_index, sender=Product.dietary_tags.through, dispatch_uid="search-tags")

