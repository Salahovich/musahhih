"""
A small analyzer over the Camel Morph MSA database: every legal vowelization of a word.

Camel Morph MSA v1.0 (https://github.com/CAMeL-Lab/camel_morph), (c) 2024 New York
University Abu Dhabi, CC BY 4.0.
"""

import re
from collections import Counter, defaultdict
from pathlib import Path

DB = Path(__file__).resolve().parent.parent / "corpora/raw/camelmorph/camel_morph_msa_v1.0.db"
KEY = str.maketrans("أإآٱىة", "اااايه")  # how the database spells its entries
MARKS = re.compile("[\u064b-\u0652\u0670]")
JOINS = str.maketrans("", "", "#_\u0670")  # signs that join the parts
WASL = re.compile("ل(?=ٱ)")


class Morphology:
    def __init__(self, path=DB):
        self.prefix, self.stem, self.suffix = (defaultdict(list) for _ in range(3))
        self.fits = {"AB": set(), "BC": set(), "AC": set()}
        parts = {"PREFIXES": self.prefix, "STEMS": self.stem, "SUFFIXES": self.suffix}
        section = ""
        for line in path.read_text(encoding="utf-8").split("\n"):
            if line.startswith("###"):
                section = line.strip("#").strip()
            elif section in parts and line.count("\t") >= 2:
                form, category, features = line.split("\t")[:3]
                f = dict(x.split(":", 1) for x in features.split(" ") if ":" in x)
                if f.get("source") == "wiki" or f.get("mod") == "e":
                    continue  # names without vowels, and the rare verbs ending in نّ
                foreign = f.get("root") == "NTWS" and f.get("pos") == "noun_prop"
                kind = f.get("pos", "")
                kind += f.get("asp", "") if kind == "verb" else ""  # verbp, verbi, or verbc for commands
                parts[section][form].append((category, f.get("diac", "").translate(JOINS), (foreign, kind)))
            elif section.startswith("TABLE") and len(line.split()) == 2:
                self.fits[section[-2:]].add(tuple(line.split()))

        self.add_participles()

    def add_participles(self):
        """Every verb أفعل has مُفعِل and مُفعَل; the database misses some, such as مُثبِت."""
        shape = re.compile("مُ([ء-ي])\u0652([ء-ي])([\u064e\u0650])([ء-ي])")
        known, categories = set(), {"\u064e": Counter(), "\u0650": Counter()}
        for entries in self.stem.values():
            for category, form, (_, kind) in entries:
                if (m := shape.fullmatch(form)) and kind == "adj":
                    known.add(form)
                    categories[m[3]][category] += 1
        verbs = {
            m.groups()
            for entries in list(self.stem.values())
            for _, form, (_, kind) in entries
            if kind == "verbp" and (m := re.fullmatch("أَ([ء-ي])\u0652([ء-ي])\u064e([ء-ي])", form))
        }
        for a, b, c in verbs:
            for vowel, seen in categories.items():
                form = f"مُ{a}\u0652{b}{vowel}{c}"
                if form not in known:
                    for category, _ in seen.most_common(1):
                        self.stem[f"م{a}{b}{c}".translate(KEY)].append((category, form, (False, "adj")))

    def vowelizations(self, word):
        """{(vowelized form, stem start, stem end, part of speech): is it a foreign name}"""
        out = self.analyses(word)
        # The noun without its ي before tanween: معانٍ from معاني, قاضٍ from قاضي
        for (form, i, j, kind), foreign in self.analyses(word + "ي").items():
            stem = re.sub("ي[\u064b-\u0650\u0652]?$", "", form)  # but not كتابيّ
            if j == len(word) + 1 and stem.endswith("\u0650") and not kind.startswith("verb"):
                out.setdefault((stem[:-1] + "\u064d", i, j - 1, kind), foreign)
        return out

    def analyses(self, word):
        key, out = word.translate(KEY), {}
        for i in range(min(len(key), 7)):
            for j in range(len(key), max(i, len(key) - 9), -1):
                for pc, pd, _ in self.prefix.get(key[:i], ()):
                    for sc, sd, (foreign, kind) in self.stem.get(key[i:j], ()):
                        if (pc, sc) not in self.fits["AB"]:
                            continue
                        for xc, xd, _ in self.suffix.get(key[j:], ()):
                            if (sc, xc) in self.fits["BC"] and (pc, xc) in self.fits["AC"]:
                                form = pd + sd + xd
                                if MARKS.sub("", form).replace("ٱ", "ا") != word:
                                    continue
                                # The ل of the article before hamzat wasl: الِاتحاد, الْاتحاد
                                for vowel in "\u0650\u0652" if WASL.search(form) else ("",):
                                    k = (WASL.sub("ل" + vowel, form).replace("ٱ", "ا"), i, j, kind)
                                    out[k] = out.get(k, True) and foreign
        return out
