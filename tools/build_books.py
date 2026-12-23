"""Build the bookshelf data from a Goodreads export.

Usage:
    python tools/build_books.py path/to/goodreads_library_export.csv

Keeps only books that have a written review (plus whatever is on the
"currently-reading" shelf), looks up each cover on Open Library, and writes
assets/js/books-data.js for books.html.
Covers are saved to assets/books/ and served from this site, so an Open Library
outage can't blank the shelf. Run it again if it reports a cover it couldn't save.
To pin a specific cover, add the book's Goodreads "Book Id" to COVER_OVERRIDES,
or to LOCAL_COVERS for an image saved in assets/books/ (when Open Library lacks a good one).
Books not yet on Goodreads go in MANUAL_BOOKS; once the export has the same
title, the export's copy wins and the manual entry is skipped. Ratings may be
fractional (3.5): the page lights part of a bolt and files it under the whole number.
MANUAL_READING, when not empty, replaces the export's currently-reading shelf.
"""
import csv
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "assets" / "js" / "books-data.js"
UA = {"User-Agent": "arvindh.dev bookshelf builder (personal site)"}

# Goodreads Book Id -> Open Library cover ID, for when the automatic pick is wrong
COVER_OVERRIDES: dict[str, int] = {
    "20518872": 8478888,  # The Three-Body Problem: title search returns a Dark Forest cover
}

# Goodreads Book Id -> image in this repo, used before any Open Library lookup
LOCAL_COVERS: dict[str, str] = {
    "233880206": "assets/books/tao-solandis.png",  # Tao Solandis isn't on Open Library
    "1126719": "assets/books/house-of-suns.jpg",  # newer edition; the Open Library scan has white borders
}

# Reviewed books that aren't in the Goodreads export (yet)
MANUAL_BOOKS = [
    {
        "id": "manual-left-hand-of-darkness",
        "title": "The Left Hand of Darkness",
        "series": "Hainish Cycle",
        "seriesNo": "4",
        "author": "Ursula K. Le Guin",
        "rating": 3,
        "review": (
            "although the concepts are ahead of its time, I just didn’t connect well with it. The second half was "
            "better than the first but it just felt lackluster. Definitely a tough read (although I liked the writing "
            "style) for me but I’m happy I was able to get one of the classics done."
        ),
        "dateRead": "2026-10-20",
        "pages": 304,
        "year": "1969",
        "cover": "https://covers.openlibrary.org/b/id/10618463-L.jpg",
        "goodreads": "https://www.goodreads.com/search?q=The+Left+Hand+of+Darkness+Le+Guin",
    },
    {
        "id": "manual-velocity-weapon",
        "title": "Velocity Weapon",
        "series": "The Protectorate",
        "seriesNo": "1",
        "author": "Megan E. O'Keefe",
        "rating": 3.5,
        "review": (
            "I liked the premise of this book and how it was uncovered at the half point of the book. The plot expands "
            "well beyond the synopsis dealing with the different factions dealing with difficulties. As a person who has "
            "worked on AI, I liked the efforts the author put into getting the details like emotional matrix to add a "
            "layer of realism through sci-fi. I found the pacing of the book a bit inconsistent. It was bit of a slow "
            "burn read for me. However, I liked the ending and how it expands to other plot lines on a broader scale. "
            "The character dynamics were handed pretty well. Will definitely read the sequel for this book."
        ),
        "dateRead": "2026-11-06",
        "pages": 544,
        "year": "2019",
        "cover": "https://covers.openlibrary.org/b/id/12817097-L.jpg",
        "goodreads": "https://www.goodreads.com/book/show/41085049",
    },
    {
        "id": "manual-slow-gods",
        "title": "Slow Gods",
        "series": None,
        "seriesNo": None,
        "author": "Claire North",
        "rating": 4,
        "review": (
            "Almost every single page in this book is rich with information, which made me think I was reading a "
            "longer book, but in a good way. Although it is a standalone novel with lots of worlds and characters, it "
            "explains them perfectly. None of the characters felt superficially added. Given the author's skillful "
            "writing, I was able to understand most of the concepts and plot she presented. Overall, it was a mix of "
            "space opera and philosophy, with a melancholic tone throughout. The author's take on a new kind of love "
            "was intriguing and thought-provoking. I really liked the world-building and the various cultures the "
            "author provided. It shows how she put effort into making sure that it made sense to the readers. However, "
            "where this book falls short is its pacing and plot. It is a bit of a slow-burn read that picks up at the "
            "end. There also seems to be some information left unexplained that I would've loved to read, for "
            "example, how the main character gets his powers and more about the Slow. Nevertheless, it was an "
            "enjoyable read for me."
        ),
        "dateRead": "2026-11-29",
        "pages": 448,
        "year": "2025",
        "cover": "https://covers.openlibrary.org/b/id/15215660-L.jpg",
        "goodreads": "https://www.goodreads.com/search?q=Slow+Gods+Claire+North",
    },
    {
        "id": "manual-there-is-no-antimemetics-division",
        "title": "There Is No Antimemetics Division",
        "series": None,
        "seriesNo": None,
        "author": "qntm",
        "rating": 3.5,
        "review": (
            "I'm new to the SCP genre, and from reading this book, it seems the key to this kind of writing is "
            "withholding information. That withholding, the feeling of not knowing, is what creates the eerie "
            "atmosphere. Although it worked on me to an extent, I was disappointed to see an entire subchapter almost "
            "completely redacted. And since it was a short read, the ending felt rushed and a bit convoluted.\n\n"
            "On the plus side, this is one of those books you can't put down, thanks to the mysteries and "
            "thought-provoking ideas it presents. The concept of antimemes is so grand, and the way the author scales "
            "and builds around it is impressive and intriguing. I loved reading about the different unknowns/anomalies "
            "and how obscure they were (especially the one that makes people forget how to ride a bicycle). Apart from "
            "the ending, the book was well-paced and kept me hooked on what would happen next. I can definitely see it "
            "being a hit among people familiar with the genre. Overall, it was a good read."
        ),
        "dateRead": "2026-12-02",
        "pages": 272,
        "year": "2025",
        "cover": "https://covers.openlibrary.org/b/id/14849629-L.jpg",
        "goodreads": "https://www.goodreads.com/search?q=There+Is+No+Antimemetics+Division+qntm",
    },
    {
        "id": "manual-timelike-infinity",
        "title": "Timelike Infinity",
        "series": "Xeelee Sequence",
        "seriesNo": "2",
        "author": "Stephen Baxter",
        "rating": 3.5,
        "review": (
            "This is one of those way-ahead-of-its-time books that pioneered the ones that came after it. It left me "
            "with more questions than I started with. I'm a hard sci-fi enjoyer (the genre is what got me into "
            "reading). It proposed intriguing and thought-provoking ideas (the wormhole experiment had me thinking all "
            "day) , although I'd be lying if I said I understood all of them. I had to do research outside the book to "
            "understand it, which I liked, for example on Grand Unified Theory, vacuum decay, etc.\n\n"
            "I believe well-executed hard sci-fi is the best of its genre. Unfortunately, this did not meet my "
            "expectations. The pacing wasn't consistent: at times the reading went smoothly, and then it would "
            "suddenly dump hard sci-fi elements, catching me off guard. I wish some of the concepts were explained "
            "more, but that's part and parcel of hard sci-fi. A book that shares some of its concepts and flow, and "
            "executes all of them well, is The Three-Body Problem. The concepts there did not require outside research "
            "and felt more natural.\n\n"
            "Focusing on the pros, I liked the vast scale it projected for such a short read. It creates an eeriness "
            "around the unknown, which I also liked. Overall, although it was a mediocre read, I would love to indulge "
            "more in this universe and read its sequel."
        ),
        "dateRead": "2026-12-22",
        "pages": 253,
        "year": "1992",
        "cover": "https://covers.openlibrary.org/b/id/13752042-L.jpg",
        "goodreads": "https://www.goodreads.com/search?q=Timelike+Infinity+Stephen+Baxter",
    },
]

# What I'm reading right now, when it's newer than the export (empty = use the export's shelf)
MANUAL_READING = [
    {
        "id": "manual-ring",
        "title": "Ring",
        "series": "Xeelee Sequence",
        "seriesNo": "4",
        "author": "Stephen Baxter",
        "pages": 443,
        "year": "1994",
        "cover": "https://covers.openlibrary.org/b/id/8740882-L.jpg",
        "goodreads": "https://www.goodreads.com/book/show/66788.Ring",
    },
]


def get_json(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)


def cover_by_isbn(isbn):
    try:
        data = get_json(f"https://openlibrary.org/isbn/{isbn}.json")
        ids = [c for c in data.get("covers", []) if c and c > 0]
        return ids[0] if ids else None
    except Exception:
        return None


def cover_by_search(title, author):
    q = urllib.parse.urlencode({"title": title, "author": author, "limit": 5, "fields": "cover_i,title"})
    try:
        docs = get_json(f"https://openlibrary.org/search.json?{q}").get("docs", [])
    except Exception:
        return None
    for d in docs:
        if d.get("cover_i"):
            return d["cover_i"]
    return None


def find_cover(gid, isbn, title, author):
    """Local image > pinned Open Library ID > ISBN lookup > title search."""
    if gid in LOCAL_COVERS:
        return LOCAL_COVERS[gid], "local"
    cover, source = COVER_OVERRIDES.get(gid), "override"
    if not cover and isbn:
        cover, source = cover_by_isbn(isbn), "isbn"
    if not cover:
        cover, source = cover_by_search(title, author), "search"
    time.sleep(0.4)  # be polite to Open Library
    return (f"https://covers.openlibrary.org/b/id/{cover}-L.jpg" if cover else None), source


def save_cover(book):
    """Swap an Open Library cover link for a copy in assets/books/, downloading it the first time.

    The file name carries the cover ID, so pinning a different cover fetches a new file.
    """
    m = re.search(r"covers\.openlibrary\.org/b/id/(\d+)-L\.jpg$", book["cover"] or "")
    if not m:
        return book
    slug = re.sub(r"[^a-z0-9]+", "-", re.sub(r"['\u2019]", "", book["title"].lower())).strip("-")
    path = f"assets/books/{slug}-{m.group(1)}.jpg"
    if not (ROOT / path).exists():
        try:
            req = urllib.request.Request(book["cover"], headers=UA)
            with urllib.request.urlopen(req, timeout=20) as r:
                image = r.read()
            if not image.startswith(b"\xff\xd8"):
                raise ValueError("not a JPEG")
        except Exception as e:
            print(f"  NOT SAVED {book['title']}: {e} (linked to Open Library for now)")
            return book
        (ROOT / path).write_bytes(image)
    return {**book, "cover": path}


def split_title(raw):
    """'The Dark Forest (Remembrance of Earth's Past, #2)' -> title, series, number."""
    m = re.match(r"^(.*?)\s*\(([^()]*?)(?:,\s*#([\d.]+))?\)$", raw)
    if not m:
        return raw.strip(), None, None
    return m.group(1).strip(), m.group(2).strip(), m.group(3)


def main(path):
    rows = list(csv.DictReader(open(path, encoding="utf-8-sig")))
    books, current = [], []
    for r in rows:
        review = r["My Review"].strip()
        reading_now = r["Exclusive Shelf"] == "currently-reading"
        if not review and not reading_now:
            continue
        title, series, number = split_title(r["Title"])
        author = re.sub(r"\s+", " ", r["Author"]).strip()
        isbn = r["ISBN13"].strip('="') or r["ISBN"].strip('="')
        gid = r["Book Id"]
        cover, source = find_cover(gid, isbn, title, author)
        print(f"  {'ok ' if cover else 'MISSING'} {source:8} {title}{'  (currently reading)' if reading_now else ''}")

        book = {
            "id": gid,
            "title": title,
            "series": series,
            "seriesNo": number,
            "author": author,
            "pages": int(r["Number of Pages"]) if r["Number of Pages"].isdigit() else None,
            "year": r["Original Publication Year"] or r["Year Published"] or None,
            "cover": cover,
            "goodreads": f"https://www.goodreads.com/book/show/{gid}",
        }
        if reading_now:
            current.append(book)
            continue
        books.append({
            **book,
            "rating": int(float(r["My Rating"] or 0)),
            "review": review,
            "dateRead": r["Date Read"].replace("/", "-") or None,
        })

    have = {b["title"].casefold() for b in books}
    for m in MANUAL_BOOKS:
        if m["title"].casefold() in have:
            print(f"  skip     {m['title']} (now in the Goodreads export)")
            continue
        print(f"  ok  manual   {m['title']}")
        books.append(m)

    if MANUAL_READING:
        print(f"  reading  {', '.join(b['title'] for b in MANUAL_READING)} (MANUAL_READING)")
        current = MANUAL_READING
    write(books, current)


def write(books, current):
    books, current = [save_cover(b) for b in books], [save_cover(b) for b in current]
    books.sort(key=lambda b: b["dateRead"] or "", reverse=True)
    OUT.write_text(
        "// Generated by tools/build_books.py from a Goodreads export — edit there, not here.\n"
        f"window.BOOKS = {json.dumps(books, ensure_ascii=False, indent=2)};\n"
        f"window.CURRENTLY_READING = {json.dumps(current, ensure_ascii=False, indent=2)};\n",
        encoding="utf-8",
    )
    print(f"\nWrote {len(books)} reviewed books and {len(current)} currently reading to {OUT}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
