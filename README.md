# مُصحِّح · Musahhih

خط يضع خطًا تحت أخطائك العربية وأنت تكتب. بلا تطبيق، بلا إضافة، بلا إنترنت.

A font that underlines Arabic mistakes as you type. No app, no plug-in, no internet.

**[جرّبه الآن · Try it](https://salahovich.github.io/musahhih/)** · [Watch the film (40 s)](promo/out/musahhih-wide.mp4)

[![انا احب اللغه العربيه](promo/out/poster-wide.jpg)](https://salahovich.github.io/musahhih/)

This repository holds programs that take **any** Arabic font and give back one that underlines mistakes.
The new font needs no app and no JavaScript: the rules live inside the font file (OpenType GSUB). They are
made for standard Arabic (fusha), not for dialects.

**Contents:** [Use it](#use-it) · [How we did it](#how-we-did-it) · [What they underline](#what-they-underline) ·
[Word and Windows](#word-powerpoint-and-other-windows-programs) · [How good it is](#how-good-it-is) ·
[What it cannot do](#what-it-cannot-do) · [Licences](#licences) · [Files](#files)

## Use it

Only want a font? Download one and install it:
[Arabic](https://salahovich.github.io/musahhih/fonts/musahhih.ttf),
[Quran](https://salahovich.github.io/musahhih/fonts/musahhih-quran.ttf),
[Hadith](https://salahovich.github.io/musahhih/fonts/musahhih-hadith.ttf).

To convert your own font you need Python 3:

    git clone https://github.com/Salahovich/musahhih.git
    cd musahhih
    pip install -r requirements.txt
    python arabic_font.py MyFont.ttf

| Program | Type in the new font | It underlines |
|---|---|---|
| `arabic_font.py` | any Arabic text | mistakes in spelling, spacing, grammar and tashkeel; text between ﴿ ﴾ is left alone |
| `quran_font.py` | ayat only | what differs from the mushaf |
| `hadith_font.py` | hadiths only, without the chain of narrators | what differs from the Prophet's words in seven books |

    python arabic_font.py MyFont.ttf
    python quran_font.py MyFont.ttf
    python hadith_font.py MyFont.ttf

These write `dist/MyFont-ArabicProof`, `-QuranProof` and `-HadithProof`, each as .ttf and .woff2. Input
can be ttf, otf, ttc, woff or woff2. The programs have the same options:

| Option | Meaning |
|---|---|
| `-o out/New.woff2` | choose the output file |
| `--name "My Font"` | name of the new font |
| `--weight 700` | weight to take from a variable font (the result is one fixed weight) |
| `--index 1` | which font of a `.ttc` collection |
| `--no-dictionary` | Arabic only: no gray lines under unknown words; the font is half as big |
| `--books bukhari muslim` | hadith only: use these books instead of all seven |

The fonts in `fonts/` are only samples for tests and for `demo/index.html`, a plain test page that shows
the fonts you made in `dist/`. To hide the underlines on some text, use `font-feature-settings: "calt" 0`.

## How we did it

### The idea

[Geist Proof](https://vercel.com/font) showed that a font can point out English mistakes. We wanted that for
Arabic, and not for one font but for every font.

A font is not only drawings. It also has a table of rules, GSUB, that swaps shapes: it is how ه gets a
different shape at the end of a word. Every browser and every Office program runs these rules while you type.
So the rules can also say: *if this word is followed by that word, draw a line*.

### 1. The first try, and why it was thrown away

The first version (in `archive/`) had lists of wrong words and also completed ayat. It worked only for words
somebody had thought of. Two decisions came out of it: general rules instead of word lists, and only point at
mistakes, never write for the user.

### 2. Rules inside a font

`arabicproof/compiler.py` turns grammar into GSUB. GSUB sees shapes one after the other. It has no words, no
memory and no "if". So the compiler builds these out of shapes nobody can see:

1. It puts an invisible anchor before and after each word: `[start] ا ل ك ت ا ب [end]`.
2. The anchors change into other anchors while rules read the first and last letters. In the end the anchor
   *is* what we know about the word: a preposition, a plural in ون, a verb after لم.
3. Some rules skip all letters and see only the anchors. Then neighbouring words stand side by side, whatever
   their length, and a rule can be as short as "preposition, then plural in ون".
4. A wrong word gets an invisible marker, and all anchors are deleted. The font's own rules then see the text
   as if nothing had happened, so correct text looks exactly as before.
5. At the very end the marker becomes a colored line as wide as the word.

A grammar rule is written once, in `arabicproof/rules.py`, with one wrong and one correct example. The tests
check both in every font.

### 3. Learning from text

* **Spelling** (`tools/train.py`): we counted the words of an Arabic Wikipedia sample. For each common word the
  program makes the ways people mistype it (ة/ه, ى/ي, a lost hamza, a missing space). A form is a mistake
  when it is much rarer than the word it stands for and never occurs in the Quran. The mistakes are then
  shortened to the few letters that tell them apart, so the rules also work for words never seen before.
* **Vowels** (`tools/train_vowels.py`): for about 94,000 words we collected every correct vowelization
  from Camel Morph MSA, the Quran and the hadith books. A vowel that no vowelization has is a mistake. Camel Morph
  also has rare readings of the smallest words, such as a command `مُنَّ` for `من`. For these words, which the books
  have hundreds of times, only the vowels of the books count. That is how `مُنْ` is found.

No neural network runs inside the font. What was learned becomes plain rules.

### 4. A whole dictionary inside the font

Rules find the mistakes people often make. They cannot find a slip of the finger such as `النواصل` for `التواصل`.
For that the font has to know every Arabic word.

* **The words** come from Camel Morph MSA. It knows 9,334 verbs, 19,994 nouns and 7,206 adjectives; with their
  beginnings and endings (`و`, `ال`, `ـها`, `ـون`) they make about 195 million written forms. We keep every stem that
  occurs in Wikipedia (30,538) and add 24,001 names and new words that Wikipedia uses often. Small
  dictionaries do not work: one with 10,000 stems underlined `جهنم`.
* **The squeeze** (`tools/train_words.py`). Nobody can put so many words in a font, but they share their
  beginnings and their endings. So the words become a small machine that reads one letter at a time and only
  remembers what may still follow. It has 64,394 states.
* **The room** (`arabicproof/lexicon.py`). Each state is an invisible shape, and a font can hold only 65,535 shapes.
  The machine for the second letter never meets the one for the fifth, so they use the same shapes again. That
  takes 30,414.
* **The gray line.** If the machine gets stuck, the word is in no dictionary. The line is gray, because this means
  "I do not know this word", not "this word is wrong". It may be a foreign name.
* **Typos are in the lists too.** Names were counted in Wikipedia, and some of them were only misspelled
  words. A name that looks like a far more common word with one letter missing or two letters swapped was
  taken out.

### 5. Keeping only rules that are right

A line under a correct word is worse than a missed mistake. Every rule was run on real texts that linguists
had corrected, and on Wikipedia, and its lines were read. Rules that were often wrong were left out, also
important ones such as the agreement of verb and subject. [The list is below](#grammar-rules).

### 6. Quran and hadith: a different problem

There the question is not "is this good Arabic?" but "is this the text?". So these are programs of their own
(`arabicproof/books.py`):

1. Every word of the book gets a shape of its own, so a whole word becomes one sign.
2. The font knows which word may follow which, and which three words stand together somewhere in the book.
3. The first word that breaks this gets the line.

### 7. Surprises on the way

* **Word hides a whole paragraph** when a font makes more than twice as many shapes as there are letters. The
  anchors did that. The rules were rewritten to change shapes instead of adding them.
* **Word put the first vowel of a word in the wrong place**, so `مِنْ` looked like `مَنْ`. The anchor before a word is made
  by splitting the first letter in two: anchor, letter. Windows puts vowels and dots right only if the letter is the
  first of the two. Now they change places at the end, and the test for Windows also compares where every vowel stands.
* **Windows cannot use a set of more than 32,767 shapes.** Seven hadith books have more different words than
  that, so some rare words share a shape, two by two.
* **Chrome and Edge give the font only the last few words while you type**, so lines came late. The book fonts
  now tie a passage together, and a web page can ask for a fresh look ([see below](#while-typing)).
* **Licences.** An earlier version had learned from GPL texts. We trained again with sources that may be
  shared. Texts with stricter licences are used only to measure.

### 8. The website and the film

* `site/` is three plain files and the converted fonts. The page draws no line itself. Its script only changes
  the text and the font.
* The film is code too, made with [Bloodshot](https://github.com/anomalyco/bloodshot). It cannot join Arabic
  letters, so `promo/film_data.py` draws each typing step with the real converted fonts. See
  [promo/README.md](promo/README.md).

The code was written together with an AI, Claude. It also judged many of the test results, so read
[the numbers](#how-good-it-is) with that in mind.

### Do it again from the start

    pip install -r requirements-dev.txt
    python tools/fetch_corpora.py       download the texts and fonts
    python tools/count_wiki.py          count words
    python tools/train.py               learn spelling
    python tools/train_vowels.py        learn vowels
    python tools/extract_hadith.py      make the hadith text
    python tools/train_words.py         make the dictionary
    python tests/test_fonts.py          check the fonts
    python tools/score.py               measure
    python tools/build_site.py          make the fonts of the website

You do not need this to convert a font: the results are in `data/`.

## What they underline

| Color | Kind | Examples |
|---|---|---|
| red | spelling | المدرسه، الي، لاكن، إستخدام |
| orange | spacing | `و كتبت`، `كيف ؟`، لايوجد |
| blue | grammar | في المسلمون، لم يكون، هذا المدرسة، خمسة سنوات |
| violet | tashkeel | في البيتُ، الكتابٌ، الشَمس، مِدرَسَةٌ |
| gray | word in no dictionary: a typing mistake, or a rare name | النواصل، القوانيين، الكتتاب |
| pink | not the text of the book (Quran and hadith fonts) | قل هو الله واحد |

### Grammar rules

| Rule | Underlined | Correct |
|---|---|---|
| plural and dual after a preposition or إنّ | في المسلمون، في المدرستان | في المسلمين، في المدرستين |
| ن dropped before the owner | مع مهندسين الشركة | مع مهندسي الشركة |
| hamza before a pronoun | في أبناءه، إن أبنائه | في أبنائه، إن أبناءه |
| verb after لم، لن، أن، أن لا، لئلا | لم يذهبون، يجب أن لا تذهبون | لم يذهبوا، يجب أن لا تذهبوا |
| predicate of كان and its sisters | كان مهم، ما زال مهم، لم يكن ممكن | كان مهما، ما زال مهما، لم يكن ممكنا |
| this and these | هذا المدرسة، هذين الدولتين | هذه المدرسة، هاتين الدولتين |
| who and which | إن المدرسة الذي | إن المدرسة التي |
| numbers 3 to 99 | خمسة سنوات، خمسة عشر طالبة، خمسة وعشرون سنة | خمس سنوات، خمس عشرة طالبة، خمس وعشرون سنة |
| words that take no tanween | في مدارسٍ كثيرة | في مدارسَ كثيرة |

These were tried and left out, because too many of their underlines were wrong:

| Rule | Underlines that were right |
|---|---|
| adjective agrees with its noun | 0% to 25% |
| verb agrees with its subject | 0% to 67% |
| plural verb after a plural noun | 0% to 50% |
| لا that forbids (`لا تذهبون`) | 2% to 13% |
| الذي and التي after any word, not only after إنّ, كان or at the start of a clause | under 50% |
| dropped ن of the dual | 13% to 58% |
| dropped ن of the plural without a preposition or إنّ before it | 50% to 86% |

### Quran and hadith

Everything typed in these fonts has to be the text of the book. Switch to the font for the quotation
and back after it; no brackets or opening words are needed. The font checks that every word is in the
book, that every three words in a row stand together somewhere in it, and that the vowels typed fit.
Vowels are optional. The first wrong word is underlined.

Left alone, so they can stand next to a quotation:

* words before a colon (`قال تعالى:`), and `قال تعالى` or `قال رسول الله صلى الله عليه وسلم` without one
* references in [ ], such as `[البقرة: 255]`, numbers and all brackets
* `أعوذ بالله من الشيطان الرجيم`, `صدق الله العظيم`, `سورة البقرة`; `رواه البخاري`, `متفق عليه`

Limits of both:

* Brackets, commas and numbers end a passage. The next one may come from anywhere in the book, so a
  skipped ayah is not noticed.
* A quotation may leave out the و or ف it begins with.
* This helps a writer; it does not replace checking the mushaf or the printed book.

Quran:

* Uthmani script (ٱلْعَٰلَمِينَ) is recognised and skipped, so mistakes in it are not found.
* Only the Hafs reading is known.

Hadith:

* The books are Sahih al-Bukhari, Sahih Muslim, Sunan Abi Dawud, Jami' at-Tirmidhi, Sunan an-Nasa'i,
  Sunan Ibn Majah and Muwatta Malik (`bukhari muslim abudawud tirmidhi nasai ibnmajah malik`).
* An underline means **"not the wording of these books"**. It does not mean that the hadith is weak: it may
  be in Musnad Ahmad or another book.
* No underline does **not** mean that the hadith is sound. The Sunan hold weak hadiths too, and only words
  are compared, not the meaning or the chain. `--books bukhari muslim` keeps to the two Sahihs.
* The font does not say which book a wording is from. A quotation from one book can pass because of another:
  `ما ليس منه فهو رد` is not in al-Bukhari, but it gets no line.
* Only entries that quote speech are held: 21,801 of 36,390 (al-Bukhari 4,809 of 7,589). Hadiths that only
  tell what the Prophet did, words of companions and chapter titles are left out and get underlined. Short
  dialogue between two of his sentences is included.
* The text is one digital edition (hadith-api). Printed editions differ in some words. A few words of the
  source are damaged: 9 were mended from other places in it, 8 were left out. A scholar of hadith should
  review the text before anyone relies on it.
* With all seven books, 2,985 rare words share a place in the font with another word, two by two, because
  Windows cannot handle more. A mistake that puts one word of such a pair for the other is not found. The
  two words always look very different.

### While typing

To save work, Chrome and Edge do not give the font the whole text at each key press or at each new
line. A font can tell them which words belong together. The Quran and hadith fonts tie all words of a
passage together, so underlines appear while typing, after a change in the middle, and on
every wrapped line (checked in Edge). What is left:

* On a wrapped line the font sees only that line. A mistake that needs words from two lines can be missed.
* A first word that is wrong gets its underline when the third word is typed, if it is a word of the book.
* In a very long paragraph without any punctuation, typing gets slower: 1,000 words take 0.03 to 0.04 s for
  each key.

In the Arabic font an underline far before the change can be old until the page draws the text again.
A web page can force that with this CSS (`demo/index.html` has it):

```css
textarea:focus { animation: refresh 1s infinite; }
@keyframes refresh {
  from, 49% { font-feature-settings: "refr" 0; }
  50%, to { font-feature-settings: "refr" 1; }
}
```

## Word, PowerPoint and other Windows programs

Tested by hand with Office 16 on Windows 10:

| Program | Mistakes found | Color of the lines |
|---|---|---|
| Word, also its PDF export | yes, while typing too | colors |
| PowerPoint | yes | colors on the slide, black in exported pictures |
| Excel | yes | black |
| Notepad, WordPad | yes | black |

Install the font first (right click, Install), then choose it by its name.

* **Word hides a whole paragraph** if the font needs more than twice as many shapes as there are
  letters. The rules are written to stay below that. Fonts that build letters from separate dots use most of it
  themselves: Noto Nastaliq Urdu does not work in Word, and Noto Naskh Arabic can fail there on a long row of very
  short words. The programs print a warning if ordinary sentences do not fit.
* Windows handles a full stop apart from the word before it, so a space before a full stop is not found.
* Not tested: OneNote, Outlook, LibreOffice, Adobe programs, Firefox, Safari, Mac and phones.

## How good it is

Measured on the real font with `tools/score.py`, on test texts not used for training
(about 100,000 words written by people and corrected by linguists: QALB 2014, QALB 2015, ZAEBUC).

| | Arabic font | with `--no-dictionary` |
|---|---|---|
| Underlined words that really are mistakes | 96.2% to 99.3% | 98.6% to 99.9% |
| Mistakes that get underlined | 75% to 81% | 64% to 68% |
| False alarms in the whole Quran (82,375 words) | 0 | 0 |

The gray line alone is right in 85% to 95% of cases. In correct newspaper text it stands under 8 or 9 of 1,000 words,
mostly foreign names, and in classical books under 8 of 1,000.

The book fonts are measured with `tools/score_books.py`, by planting one mistake in a correct passage:

| Planted mistake | Quran: found | Hadith: found |
|---|---|---|
| word replaced | 99% | 98% |
| word dropped | 99% | 96% to 97% |
| two words swapped | 100% | 100% |
| word misspelled | 100% | 98% |
| wrong vowel on a last letter | 96% | 89% |
| wrong vowel inside a word | 95% | 84% |
| word replaced in a passage of 2 or 3 words | 99% | 96% |

| Correct text | False alarms |
|---|---|
| Quran, with or without vowels, whole or in parts | 0 of 82,375 words |
| Same, in five other digital spellings | 0 in the three simple ones, 15 in Uthmani, 311 in the rare "uthmani-min" (of 82,456 words) |
| Hadith without vowels | 0 of 487,312 words |
| Hadith with vowels | 36 of 487,312 words; most are vowel typos of the source, such as two vowels on one letter |
| Hadith as the source writes it, with its old spellings and punctuation | 22 of 458,594 words |

These two texts are also what the fonts were made from, so this says nothing about other editions. More books
mean more accepted wordings: that is why the hadith font finds a little less than the Quran font.

Vowels in the Arabic font are measured with `tools/score_tashkeel.py`:

| | Result |
|---|---|
| Wrong vowel inside an ordinary word | 68% found (news), 72% (classical books) |
| False alarms | 0.3 (news) to 2.2 (classical) per 1,000 vowelized words |

Read these with care:

* Almost all of those hits are spelling, spacing and unknown words. Grammar rules fired only about 100 times in
  the test texts and about 950 times in the training texts, so their precision is less certain. Of those 950,
  the annotators had corrected 78%. The AI judged nearly all the others to be real mistakes too (see below).
* The newer grammar rules (dual, dropped ن, hamza before a pronoun, relative pronouns, numbers 11 to 99, words
  without tanween) were also read by the AI in Wikipedia articles not used to tune them: about 570 underlines,
  1 wrong, since fixed. The rarest rules had only a few underlines to read.
* One small fix (`لم يحي`) came from reading the test results; everything else was tuned on the training texts.
* Annotators missed some clear grammar mistakes (`لم يبقى`, `ثلاثة سنوات`). We keep
  a list of them, and the "checked" column of the score counts them as mistakes. The list quotes the test
  texts, so it is not in this repository. It was made by the AI that wrote the rules, so an Arabic teacher
  should review it.
* Case endings are mostly not checked. `tools/score_tashkeel.py` prints 90% to 100%, but only for the exact
  patterns that have a rule (such as `في البيتُ`). `ذهبَ الولدَ` is not found.
* A vowel that makes another real word is not found: `عَلِمَ` for `عِلْم` is fine by itself. The vowels of
  about 94,000 words are known; other words are left alone.
* The false alarms on vowels of ordinary words were looked at while tuning, so those numbers are
  slightly optimistic too.
* Old classical books get about 2 false alarms per 1,000 words, not counting spacing and gray lines.
* Newspapers that skip hamzas on purpose (`الى`, `ان`) get many red lines.

## What it cannot do

* It underlines; it does not correct or explain.
* It sees letters and neighbouring words, not meaning. It cannot find the subject of a long sentence,
  so no underline does not mean no mistake.
* A mistake that makes another real word gets no gray line: `علي` for `على`.
* The dictionary does not check that a beginning and an ending go together, so a few impossible words pass.
* Old poetry may put tanween on words that take none (`مدارسٍ`). The font underlines it.
* `من المهندسون؟` (who are the engineers?) is flagged, because من also means "from".

## Fonts

`tests/test_fonts.py` checks that correct text is drawn exactly as before and that every rule works.
`tests/test_windows.py` does the same with the text engine of Windows. Both test all three programs;
`--arabic`, `--quran` or `--hadith` tests only some, so they can run side by side. Results on 18 free fonts:

* Arabic program: 17 pass both tests. Noto Nastaliq Urdu has too little room in Word (see above).
* Quran program: 16 pass both tests. Noto Nastaliq Urdu and, on one crowded line, Noto Naskh Arabic have too
  little room in Word.
* Hadith program: this version was tested on Amiri, IBM Plex Sans Arabic and Scheherazade New. The other fonts were
  tested with an older version.
* All 18 have room for the dictionary. A font with more than about 25,000 shapes of its own does not; the program
  says so and leaves the gray line out.
* Noto Naskh Arabic: rules work, but there is little room in Word.
* Aref Ruqaa: works, but the line under a few words is up to a third too long.
* Scheherazade New: works, but in Windows the line under a few words has a slightly different length.

Fonts with no joining rules (GSUB) or with COLR v1 colors are refused. Many fonts that come with Windows were tried
with an older version of the programs, not with this one.

| | Arabic | Quran | Hadith |
|---|---|---|---|
| ttf grows by | 9.5 to 10.3 MB, 5.6 without the dictionary | 2.8 to 3.5 MB | 11 to 11.5 MB |
| sample woff2 | 2.3 to 2.4 MB | 0.9 to 1.0 MB | 2.7 to 2.9 MB |
| time to convert | under 1 minute | under 1 minute | 2 to 5 minutes |
| time per word without vowels (1 to 3 µs before) | 42 µs, 14 without the dictionary | 10 to 14 µs | 42 to 54 µs |
| time per word with vowels (2 to 6 µs before) | 60 µs, 32 without the dictionary | 24 to 29 µs | 58 to 74 µs |

In browsers, rendering was checked in Edge on Windows. The colors need support for COLR fonts.

## Licences

* You need the right to modify the font you convert. Fonts under the Open Font License allow it, but
  some reserve their name: a converted IBM Plex may not be called "Plex", so use `--name`.
* The code is under the [MIT licence](LICENSE). The files below have licences of their own.
* The fonts in `fonts/` are under the Open Font License (texts in the same folder), and so are the fonts of
  the website ([texts](https://salahovich.github.io/musahhih/fonts/licenses/)).
* `data/vowels.json` is learned from [Camel Morph MSA](https://github.com/CAMeL-Lab/camel_morph)
  (New York University Abu Dhabi, CC BY 4.0), the hadith books of
  [hadith-api](https://github.com/fawazahmed0/hadith-api) (public domain) and the Quran. No GPL source is
  used for training. Camel Morph asks for credit; the tool writes it into every converted font
  (name 10, "description"). Please keep it.
* Its authors say the Camel Morph word list was started from an older one, CALIMA Star / SAMA, and then
  corrected by hand. They publish the result under CC BY 4.0, and this project relies on that.
* `data/words.txt` is made from Camel Morph MSA (CC BY 4.0), words and names counted in Arabic Wikipedia (CC BY-SA), the
  Quran and the hadith books, and is shared under CC BY-SA 4.0.
* `data/quran_full.json` is the Quran text of [Tanzil](https://tanzil.net) (CC BY 3.0). It must stay unchanged
  and name its source if you share it.
* `data/hadith/` is taken from hadith-api (public domain) by `tools/extract_hadith.py`.
* `data/model.json` is learned from Arabic Wikipedia (CC BY-SA) and the Quran text only. It holds word lists and rules from counting,
  not Wikipedia text, and is shared under CC BY-SA 4.0.
* QALB, ZAEBUC, PADT and Tashkeela have stricter licences. They are used only for scoring and are
  not in this repository. `tools/fetch_corpora.py` downloads them from their own pages. Keep `corpora/` out of any
  public copy (`.gitignore` already does).

## Files

    arabic_font.py            the program for spelling, spacing, grammar and tashkeel
    quran_font.py             the program for ayat
    hadith_font.py            the program for hadiths
    arabicproof/program.py    what the programs share: options, names, credits
    arabicproof/rules.py      the grammar and tashkeel rules, with an example for each
    arabicproof/words.py      closed word lists (prepositions, إنّ, كان, ...)
    arabicproof/dictionary.py wrong vowels inside words
    arabicproof/lexicon.py    words that are in no dictionary
    arabicproof/books.py      text that has to be a book: Quran, hadith
    arabicproof/compiler.py   turns rules into GSUB
    tools/fetch_corpora.py    1. download the texts
    tools/count_wiki.py       2. count words
    tools/train.py            3. learn data/model.json
    tools/morphology.py       reads the Camel Morph database
    tools/train_vowels.py     4. learn data/vowels.json
    tools/extract_hadith.py   4. make data/hadith/
    tools/train_words.py      4. learn data/words.txt, the dictionary
    tools/try_rules.py        shows what a rule underlines in ordinary text, to judge it by eye
    tools/score.py            5. measure precision and recall per rule
    tools/score_books.py      6. measure the Quran and hadith fonts
    tools/score_tashkeel.py   7. measure tashkeel in the Arabic font
    tests/test_fonts.py       checks a font with HarfBuzz, as browsers draw it
    tests/test_windows.py     checks a font as Windows and Office draw it
    data/                     what was learned, the Quran and the hadith books
    demo/                     a plain test page for the fonts in dist/
    site/                     the website; its fonts are only on the branch gh-pages
    tools/build_site.py       makes the fonts of the website
    promo/                    the film, see promo/README.md
    archive/                  the older versions, including the Quran autocomplete
