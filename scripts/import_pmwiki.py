#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = ["beautifulsoup4>=4.12", "markdownify>=0.13", "pillow>=11"]
# ///
"""Import the whole old PmWiki site into Astro content: every news post and page, with photos and files.

    scripts/import_pmwiki.py [--cache .cache/pmwiki]

The wiki pages are found through the change log, the sitemap, the news archives and
the links between pages. Everything fetched is cached, so re-runs are offline and
cheap. Fetched data is untrusted: it is only parsed (BeautifulSoup, Pillow), never
executed.

Photos are re-encoded as WebP (max 1600 px, EXIF orientation applied, all
metadata dropped, so no camera serials or GPS positions are published), next to the
entry that shows them. Other linked files (PDFs, audio) are stored as they are, at
their old address under public/uploads/. The old addresses of pages and photos and
their new URLs are written to src/data/pmwiki-urls.json, so the old links keep working.
"""

import argparse
import gzip
import hashlib
import io
import json
import re
import shutil
import time
import urllib.error
import urllib.request
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse

from bs4 import BeautifulSoup, NavigableString, Tag
from markdownify import markdownify
from PIL import Image, ImageOps, UnidentifiedImageError

BASE = "https://sargeliai.org"
HOSTS = {"sargeliai.org", "www.sargeliai.org"}
USER_AGENT = "sargeliai-migration/1.0 (one-time import of sargeliai.org into its new site)"
ROOT = Path(__file__).resolve().parent.parent
NEWS_DIR = ROOT / "src/content/naujienos"
PAGES_DIR = ROOT / "src/content/puslapiai"
ASSETS_DIR = ROOT / "src/assets"
PUBLIC_DIR = ROOT / "public"
UPLOADS_DIR = PUBLIC_DIR / "uploads"
URL_MAP = ROOT / "src/data/pmwiki-urls.json"

MAX_SIDE = 1600
QUALITY = 82
# Uploads without an extension are photos too.
PHOTO_TYPES = {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".tif", ".tiff", ".webp", ""}
MAX_FILE = 100 * 2**20  # GitHub refuses larger files
LARGE_FILE = 25 * 2**20  # some static hosts (e.g. Cloudflare Pages) refuse larger files
LT_ASCII = str.maketrans("ąčęėįšųūžĄČĘĖĮŠŲŪŽ", "aceeisuuzACEEISUUZ")
THUMB_RE = re.compile(r"^th\d+---[0-9a-f]*--(.+)\.jpg$")
FILE_INFO_RE = re.compile(r"^.+\.\w{3,4}: \d+x\d+")
DATE_RE = re.compile(r"^(\d{4})-(\d{1,2})-(\d{1,2})")
# a date ("2010-12-21-1", "2011-09 23-24") in front of a title
DATE_PREFIX_RE = re.compile(r"^\d{4}-\d{1,2}(?:[-\s.]+\d{1,2}){0,3}[\s:–-]*")
HEADING_RE = re.compile(r"^h[1-6]$")
FILE_NAME_RE = re.compile(r"(Attach:)?\S+\.\w{3,4}")

# Things worth a look after an import (missing uploads, large files, ...), printed at the end.
NOTES: defaultdict[str, list[str]] = defaultdict(list)


@dataclass(frozen=True)
class PageSpec:
    slug: str
    title: str
    section: str | None
    order: int
    # None: the start of the text
    summary: str | None
    # (wiki page, heading to insert above it); merged in order
    sources: tuple[tuple[str, str | None], ...]
    # drop everything before this text (leftover wiki navigation)
    start_at: str | None = None
    # shown below this page instead of in the menu
    parent: str | None = None


VDC = "SargeliųBendruomenėsCentrasVaikųDienosCentrasVDCIrNeįgaliųjųReabilitacijosCentrasNRC"
NRC = "SargeliųNeįgaliųjųReabilitacijosCentras"
# The same group without its Lithuanian letters, created by a broken link.
VDC_ASCII = VDC.encode("ascii", "ignore").decode()

PAGES = (
    PageSpec(
        "vaiku-dienos-centras",
        "Vaikų dienos centras",
        "veikla",
        1,
        "Akredituotas vaikų dienos centras: užimtumas, edukacijos, stovyklos ir pagalba šeimoms.",
        ((f"{VDC}/{VDC}", None),),
        start_at="Sargelių vaikų dienos centro veikla reikšminga",
    ),
    PageSpec(
        "neigaliuju-reabilitacijos-centras",
        "Neįgaliųjų reabilitacijos centras",
        "veikla",
        2,
        "Socialinės reabilitacijos paslaugos asmenims su negalia bendruomenėje.",
        ((f"{NRC}/{NRC}", None),),
    ),
    PageSpec(
        "projektai",
        "Projektai",
        "veikla",
        4,
        "Įgyvendinti ir vykdomi projektai bei jų finansavimas.",
        (("Projektai/Projektai", None),),
    ),
    PageSpec(
        "gamta",
        "Gamta",
        "krastas",
        1,
        "Pelkės, miškapievės ir raistai aplink Sargelius.",
        (("Gamta/Krastas", None),),
    ),
    PageSpec(
        "lankytinos-vietos",
        "Lankytinos vietos",
        "krastas",
        2,
        "Praviršulio ežeras, Šiluva, Dubysos slėnis ir kitos vietos netoliese.",
        (("Turizmas/LankytinosVietos", None),),
    ),
    PageSpec(
        "turizmo-sodyba",
        "Turizmo sodyba",
        "krastas",
        3,
        "Atskiras namas pamiškėje poilsiui kaime.",
        (("Turizmas/Agroturizmas", None),),
    ),
    PageSpec(
        "bendruomene",
        "Apie bendruomenę",
        "apie-mus",
        1,
        "Misija, vizija, vertybės ir mūsų veiklos kryptys.",
        (("Main/HomePage", None),),
    ),
    PageSpec(
        "dokumentai",
        "Dokumentai ir ataskaitos",
        "apie-mus",
        2,
        "Įstatai, tvarkos, veiklos ir finansinės ataskaitos.",
        (("Dokumentai/Dokumentai", None),),
    ),
    PageSpec(
        "laikrastis",
        "Laikraštis",
        "apie-mus",
        3,
        "Straipsniai apie tradicijas, šventes ir krašto istoriją.",
        (("Laikas/Laikas", None),),
    ),
    PageSpec(
        "publikacijos",
        "Publikacijos",
        "apie-mus",
        4,
        "Mūsų leidiniai ir publikacijos apie mus.",
        (("Publikacijos/Bendruomenes", "Mūsų leidiniai"), ("Publikacijos/Apie", "Publikacijos apie mus")),
    ),
    PageSpec(
        "kontaktai",
        "Kontaktai",
        None,
        1,
        "Kaip su mumis susisiekti ir mus rasti.",
        (("Kontaktai/Kontaktai", None), ("Kontaktai/KaipMusRasti", "Kaip mus rasti")),
    ),
)

# Photos for pages without a good one of their own: uploads from elsewhere on the old
# site, mostly news posts about the same activity. Keyed by page slug.
COVERS = {
    "gamta": "Naujienos/pusis bonzai.jpg",
    "lankytinos-vietos": "Naujienos/ezras Pravirsulio.jpg",
    # its own photos are tall; a card crops them to the middle
    "vaiku-dienos-centras": "Naujienos/Taurus12.jpg",
    "neigaliuju-reabilitacijos-centras": "Naujienos/senjorai.jpg",
    "projektai": "Naujienos/didziuliai3.jpg.jpg",
    "prasymas-lankyti": "Naujienos/Stovykla.jpg",
    "mpp-projekto-vykdymas": "Naujienos/stendas081107.jpg",
    "socialine-darbo-ir-apsaugos-ministerija-2014": "Naujienos/fabrikas1.jpg",
    "vasaros-stovykla-2007": "Projektai/0701_piesimas.jpg",
    "vasaros-stovyklos-2011-programa": "Naujienos/stovykla11_b.jpg",
    "bendruomene": "Naujienos/Dagotuves13.jpg",
    "dokumentai": "Naujienos/Sargveliava.jpg",
}

# Wiki pages listed on one of the pages above instead of in the menu, in this order:
# (parent, wiki page, slug, title; None = the wiki page's title).
SUBPAGES = (
    ("vaiku-dienos-centras", f"{VDC_ASCII}/2026-01-08", "prasymas-lankyti", "Prašymas lankyti VDC ir NRC"),
    ("projektai", "Projektai/Heifer", "heifer", "Heifer International – Baltijos labdaros fondas"),
    ("projektai", "Projektai/MPP", "mazuju-projektu-programa", None),
    ("projektai", "Projektai/MPPVykdymas", "mpp-projekto-vykdymas", None),
    ("projektai", "Projektai/VasarosStovykla2007", "vasaros-stovykla-2007", None),
    ("projektai", "Projektai/VasarosStovykla2007Rezultatai", "vasaros-stovyklos-2007-rezultatai", None),
    ("projektai", "Projektai/VasarosStovykla2011", "vasaros-stovyklos-2011-programa", None),
    ("projektai", "Projektai/VasarosStovykla", "vasaros-stovykla", None),
    ("projektai", "Projektai/KaimoTinklas", "kaimo-tinklas", "Kaimo tinklo projektas"),
    (
        "projektai",
        "Projektai/SocialinėDarboIrApsaugosMinisterija2012",
        "socialine-darbo-ir-apsaugos-ministerija-2012",
        None,
    ),
    ("projektai", "Projektai/EismoSaugumasBendruomenėse2012", "eismo-saugumas-bendruomenese-2012", None),
    (
        "projektai",
        "Projektai/SocialinėDarboIrApsaugosMinisterija",
        "socialine-darbo-ir-apsaugos-ministerija-2014",
        None,
    ),
    ("projektai", "Projektai/SocialinėDarboIrApsaugosMinisterija2016", "vietos-gyventoju-uzimtumo-skatinimas", None),
    ("projektai", "Projektai/SargeliųVaikųDienosCentras", "vaiku-jaunimo-centro-veikla", None),
    ("gamta", "Gamta/Augalai", "augalai", None),
    ("gamta", "Gamta/Epipactis", "epipactis", None),
    ("gamta", "Gamta/Fungi", "grybai", "Grybai"),
    ("gamta", "Gamta/Birds", "pauksciai", None),
    ("gamta", "Gamta/Drugeliai", "drugeliai", None),
    ("gamta", "Gamta/Odonata", "laumzirgiai", None),
    ("gamta", "Gamta/Rarespecies", "reti-drugeliai-ir-zirgeliai", None),
    ("gamta", "Gamta/2008", "retos-rusys-2007-2008", None),
    ("gamta", "Gamta/2009", "retos-rusys-2009", None),
    ("publikacijos", "Publikacijos/Proceeding2012", "konferencijos-leidinys-2012", None),
)
# Where the text starts on a subpage (the group header comes first).
SUBPAGE_START = {f"{VDC_ASCII}/2026-01-08": "Sargelių bendruomenės centras (toliau – Centras), "}

# Pages in these groups whose name starts with a date are news posts.
NEWS_GROUPS = {"Naujienos", "Laikas"}
# Dated pages elsewhere: wiki page -> (date, title; None = the wiki page's title).
NEWS_EXTRA = {
    "Projektai/2009-10-Dovanojimas": (date(2009, 10, 2), None),
    "MildosSvente/FestOfGoddessMilda": (date(2014, 4, 2), "Mildos šventė balandžio 26 d."),
    "MildosSvente/Milda": (date(2014, 4, 3), "Mildos šventė „Su meile“ balandžio 26 d."),
    "MildosŠventė/Milda": (date(2014, 4, 26), "Mildos šventė „Su meile“"),
    # Newspaper articles titled with the author's name or just "Laikraštis"
    "Laikas/2014-05-10": (date(2014, 5, 10), "Islandija – avių, visur veikiančio interneto ir vulkanų šalis"),
    "Laikas/2015-06-18": (date(2015, 6, 18), "Rasų šventė"),
}
# The community newspaper: its articles are about the community, whatever words they use.
FIXED_CATEGORY = {"Laikas": "bendruomene", "MildosSvente": "bendruomene", "MildosŠventė": "bendruomene"}

SYSTEM_GROUPS = {"Site", "SiteAdmin", "PmWiki"}
SYSTEM_PAGES = {"GroupHeader", "GroupFooter", "RecentChanges", "AllRecentChanges"}
SKIP = {"Naujienos/2011-11-03": "no content: only a broken Google Calendar button pasted as text"}
# Earlier copies of a page: their old URL leads to the copy that is imported.
ALIASES = {
    "Naujienos/2011-07Stovykla": "Naujienos/2011-07-06",
    # the same post with fewer photos, made by mistake under "2026-06-8"
    "Naujienos/2026-06-8": "Naujienos/2026-06-08",
}

# Captions on the old site that are not Lithuanian (alt texts were often EN/DE).
TRANSLATIONS = {
    "Double pine": "Dviguba pušis",
    "Chapel in Šiluva": "Koplyčia Šiluvoje",
    "Lyduvėnai railway bridge": "Lyduvėnų geležinkelio tiltas",
    "Old pine": "Sena pušis",
    "Old oak": "Senas ąžuolas",
    "Ophrys insectifera": "Musinis ofris (Ophrys insectifera)",
}


def slugify(text: str, maxlen: int = 60) -> str:
    text = re.sub(r"[^a-z0-9]+", "-", text.translate(LT_ASCII).lower()).strip("-")
    return text[:maxlen].rstrip("-")


def clean_title(text: str) -> str:
    return re.sub(r"\s*!+\s*$", "", " ".join(text.split()))


def page_url(path: str) -> str:
    return f"{BASE}/{quote(path)}"


def upload_url(path: str) -> str:
    """Canonical URL of an upload, whatever encoding the link used."""
    return f"{BASE}{quote(unquote(path))}"


def wiki_name(href: str) -> str | None:
    """The wiki page ("Group/Name") a link points to; None for uploads, actions and other sites."""
    url = urlparse(href)
    query = parse_qs(url.query)
    if url.netloc not in HOSTS or query.get("action", ["browse"])[0] != "browse":
        return None
    path = query["n"][0] if "n" in query else unquote(url.path).strip("/")
    if "/" not in path:
        path = path.replace(".", "/", 1)
    return path if path.count("/") == 1 and not path.startswith(("uploads/", "pub/")) else None


class Fetcher:
    def __init__(self, cache: Path):
        self.cache = cache
        cache.mkdir(parents=True, exist_ok=True)

    def get(self, url: str) -> bytes:
        """The response body; FileNotFoundError if the server has none (cached too)."""
        path = self.cache / hashlib.sha256(url.encode()).hexdigest()[:32]
        missing = path.with_suffix(".404")
        if missing.exists():
            raise FileNotFoundError(url)
        if not path.exists():
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            try:
                with urllib.request.urlopen(req, timeout=120) as response:
                    path.with_suffix(".part").write_bytes(response.read())
                path.with_suffix(".part").replace(path)
            except urllib.error.HTTPError as exc:
                if exc.code not in (403, 404, 410):
                    raise
                missing.touch()
                raise FileNotFoundError(url) from exc
            finally:
                time.sleep(0.2)
        return path.read_bytes()

    def page(self, wiki_path: str) -> BeautifulSoup:
        return BeautifulSoup(self.get(page_url(wiki_path)), "html.parser")

    def wikitext(self, wiki_path: str) -> Tag:
        soup = self.page(wiki_path)
        node = soup.find("div", id="wikitext")
        if node is None:
            raise ValueError(f"no #wikitext on {wiki_path}")
        group, name = wiki_path.split("/")
        # A page list that includes this very page repeats it (recursively, up to the wiki's limit).
        for fpl in node.select("div.fpltemplate"):
            if not fpl.decomposed and fpl.find("a", id=f"a{name}"):
                fpl.decompose()
        # (:audio file:) is disabled on the old site and shows as code; link the file instead.
        for code in node.select("code.obsolete-markup"):
            if m := re.search(r"\(:audio\s+(.+?):\)", code.get_text()):
                link = soup.new_tag("a", href=f"{BASE}/uploads/{quote(group)}/{quote(m[1])}")
                link.string = m[1]
                code.replace_with(link)
        return node


def title_of(soup: BeautifulSoup, wiki_path: str) -> str:
    """The page's title; the page name when it has none."""
    h1 = soup.select_one("#wikititle h1.pagetitle")
    return clean_title(h1.get_text(" ")) if h1 else wiki_path.split("/")[1]


def discover(fetcher: Fetcher) -> list[str]:
    """Every wiki page reachable from the change log, the sitemap and the home page."""
    found: set[str] = {"Main/HomePage"}
    changes = fetcher.wikitext("Site/AllRecentChanges")
    for item in changes.find_all("li"):
        if (link := item.find("a")) and "wikilink" in link.get("class", []):
            found.add(wiki_name(link["href"]))
    sitemap = fetcher.get(f"{BASE}/?action=sitemap&f=sitemap.txt.gz")
    found.update(wiki_name(line) for line in gzip.decompress(sitemap).decode().split())
    found.discard(None)
    missing: set[str] = set()
    queue = sorted(found)
    while queue:
        name = queue.pop()
        group = name.split("/")[0]
        if group in SYSTEM_GROUPS:
            continue
        try:
            soup = fetcher.page(name)
        except FileNotFoundError:
            missing.add(name)
            continue
        # The news archives show their posts in full, not as links.
        listed = {f"{group}/{a['id'][1:]}" for a in soup.select("#wikitext div.fpltemplate h2 > a[id]")}
        for link in soup.select("#wikitext a[href], #wikileft a[href]"):
            if not {"createlink", "createlinktext"} & set(link.get("class", [])):
                listed.add(wiki_name(link["href"]))
        for new in sorted(listed - found - {None}):
            found.add(new)
            queue.append(new)
    return sorted(found - missing)


@dataclass
class Photo:
    url: str
    caption: str
    # set for a photo that stays in the text: the placeholder where it goes
    marker: str | None = None


def original_url(img: Tag) -> str | None:
    """Map an <img> (possibly a PmWiki thumbnail) to its original upload URL."""
    src = urlparse(img.get("src", ""))
    parts = unquote(src.path).split("/")
    if "uploads" not in parts:
        return None
    group, name = parts[parts.index("uploads") + 1], parts[-1]
    link = img.find_parent("a")
    if link and "upname=" in link.get("href", ""):
        name = parse_qs(urlparse(link["href"]).query)["upname"][0]
    elif m := THUMB_RE.match(name):
        name = m.group(1)
    return f"{BASE}/uploads/{quote(group)}/{quote(name)}"


def caption_for(img: Tag) -> str:
    holder = img.find_parent("div", class_="imgcaption")
    caption = holder.find(class_="caption") if holder else None
    # "Tetervinas<br/> (<em>Tetrao tetrix</em>)": no spaces inside the parentheses
    text = re.sub(r"\(\s+", "(", re.sub(r"\s+([),.;:])", r"\1", caption.get_text(" ", strip=True))) if caption else ""
    if not text:
        title = img.get("title") or img.get("alt") or ""
        text = "" if FILE_INFO_RE.match(title) else title.split(" / ")[0].strip()
    # species without a Lithuanian name: "(Hyles galii (Rottemburg, 1775))"
    if (m := re.fullmatch(r"\((.*)\)", text)) and m[1].count("(") == m[1].count(")"):
        text = m[1].strip()
    return TRANSLATIONS.get(text, text)


def name_below(photo: Tag) -> Tag | None:
    """The paragraph that names a photo standing on its own, if any:
    <div class="img">...</div><p><br/> <em>Maculinea rebeli</em> (Hirschke, 1904)</p>."""
    p = photo.find_next_sibling()
    if p is None or p.name != "p":
        return None
    parts = [c for c in p.contents if not (isinstance(c, NavigableString) and not c.strip())]
    return p if len(parts) >= 2 and parts[0].name == "br" and parts[1].name == "em" else None


def is_empty_section(heading: Tag) -> bool:
    """True if nothing but (empty) subheadings follows the heading, up to the next one of its level."""
    for node in heading.next_siblings:
        if isinstance(node, Tag) and HEADING_RE.match(node.name):
            if node.name <= heading.name:
                return True
        elif node.get_text(strip=True):  # empty for comments
            return False
    return True


def extract(root: Tag, relink=None) -> tuple[str, list[Photo]]:
    """Split a #wikitext node into Markdown body text and the photos it shows.

    relink(root) can point the links elsewhere before the conversion.
    """
    for hidden in root.select("div[style*='display: none'], div[style*='display:none'], a.createlink"):
        hidden.decompose()
    if archive := root.find(string=re.compile("įrašų archyvai")):
        block = archive.find_parent("div")
        for hr in (block.find_previous_sibling("hr"), block.find_next_sibling("hr")):
            if hr is not None:
                hr.decompose()
        block.decompose()
    # Links to missing pages and uploads: keep the words, drop bare file names.
    for link in root.select("a.createlinktext"):
        if FILE_NAME_RE.fullmatch(link.get_text(strip=True)):
            link.decompose()
        else:
            link.unwrap()
    for link in root.select("a.selflink"):
        link.unwrap()

    photos: list[Photo] = []
    # A photo with its name below stays where it is in the text (e.g. one example species
    # under each year); placeholders mark the spots until the photo is saved.
    for photo in root.select("div.img"):
        if (img := photo.find("img")) and (url := original_url(img)) and (name := name_below(photo)):
            name.find("br").decompose()
            marker = f"PHOTOMARKER{len(photos)}"
            photos.append(Photo(url, name.get_text(" ", strip=True), marker))
            placeholder = root.new_tag("p")
            placeholder.string = marker
            photo.replace_with(placeholder)
    for img in root.find_all("img"):
        url, caption = original_url(img), caption_for(img)
        if url and "logo" not in f"{url} {caption}".lower() and all(p.url != url for p in photos):
            photos.append(Photo(url, caption))
    for node in root.select("span.thumblist, table.thumbtable, div.imgcaption, div.frame, img"):
        if not node.decomposed:
            node.decompose()

    for anchor in root.find_all("a"):
        if not anchor.get("href") or not anchor.get_text(strip=True):
            anchor.decompose()
        elif (text := anchor.string) and text.startswith("Attach:"):
            text.replace_with(text.removeprefix("Attach:").strip())
    # Photo layouts and photo galleries under headings leave empty tables and sections behind.
    for table in root.find_all("table"):
        if not table.decomposed and not table.get_text(strip=True):
            table.decompose()
    for heading in [h for h in root.find_all(HEADING_RE) if is_empty_section(h)]:
        heading.decompose()
    for h1 in root.find_all("h1"):
        h1.name = "h2"
    # PmWiki keeps source line breaks inside paragraphs; keep them as hard breaks.
    for p in root.find_all("p"):
        for text in list(p.find_all(string=True)):
            lines = text.strip("\n").split("\n")
            if len(lines) > 1:
                new: list = []
                for i, line in enumerate(lines):
                    if i:
                        new.append(BeautifulSoup("<br/>", "html.parser").br)
                    new.append(NavigableString(line))
                text.replace_with(*new)
    if relink:
        relink(root)

    md = markdownify(str(root), heading_style="ATX", bullets="-", newline_style="BACKSLASH")
    return tidy_markdown(md), photos


# "•", "·" and "*" typed as list markers ("*" comes escaped from markdownify), "1." lists
LIST_ITEM_RE = re.compile(r"^\s*(?:[•·]\s*|\\\*\s+|\d+\.\s+)")


def tidy_markdown(md: str) -> str:
    out: list[str] = []
    for raw in md.splitlines():
        line = raw.rstrip()
        if line.strip("* ") in {"Įrašų nėra.", "\\"} or re.fullmatch(r"#+|-|\\\*", line.strip()):
            continue
        if LIST_ITEM_RE.match(line):
            line = re.sub(r"^\s*(?:[•·]\s*|\\\*\s+)", "- ", line).rstrip("\\").rstrip()
            if out and out[-1]:
                out[-1] = out[-1].rstrip("\\").rstrip()
                if not LIST_ITEM_RE.match(out[-1]) and not out[-1].startswith("- "):
                    out.append("")
        out.append(line.lstrip() if line.lstrip().startswith(("#", "-")) else line)
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()
    # a hard line break (backslash) before a blank line or at the very end is a leftover
    return re.sub(r"\\(?=\n\n|$)", "", text).rstrip() + "\n"


def plain(md: str) -> str:
    """Markdown as plain text, roughly."""
    md = re.sub(r"\]\([^)]*\)", "]", md)
    md = re.sub(r"\s*\(\s*<https?://[^>]*>\s*\)|<https?://[^>]*>", "", md)
    return re.sub(r"[\\*_#>\[\]]|^\s*- ", "", md, flags=re.M).replace("\n", " ").strip()


def summarize(md: str, limit: int = 180) -> str:
    for para in md.split("\n\n"):
        text = re.sub(r"[\\*_#>\[\]]|\((?:http|mailto:)[^)]*\)", "", para).replace("\n", " ").strip()
        if len(text) > 40:
            if len(text) <= limit:
                return text
            return text[:limit].rsplit(" ", 1)[0].rstrip(",;:–-") + "…"
    return ""


def guess_category(title: str, body: str) -> str:
    for text in (title, body):
        low = text.lower()
        if "projekt" in low:
            return "projektai"
        if "vdc" in low or "vaik" in low or "stovykl" in low:
            return "vaiku-dienos-centras"
        if "neįgal" in low or "senjor" in low or "nrc" in low:
            return "neigaliuju-centras"
    return "bendruomene"


def save_photo(
    fetcher: Fetcher, url: str, dest_dir: Path, used: set[str], stem: str | None = None, max_side: int = MAX_SIDE
) -> str | None:
    stem = stem or slugify(Path(unquote(urlparse(url).path)).stem.removesuffix(".jpg"), 50) or "nuotrauka"
    name, n = f"{stem}.webp", 2
    while name in used:
        name, n = f"{stem}-{n}.webp", n + 1
    # Converting takes a while, so the result is cached as well.
    webp = fetcher.cache / "webp" / f"{hashlib.sha256(f'{url} {max_side} {QUALITY}'.encode()).hexdigest()[:32]}.webp"
    if not webp.exists():
        try:
            data = fetcher.get(url)
            with Image.open(io.BytesIO(data)) as raw:
                img = ImageOps.exif_transpose(raw)
                img = img.convert("RGBA" if img.mode in ("RGBA", "LA", "P") else "RGB")
                img.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
                webp.parent.mkdir(exist_ok=True)
                img.save(webp, "WEBP", quality=QUALITY, method=6)
        except Exception as exc:  # broken uploads exist on the old site; skip them
            reason = "not an image" if isinstance(exc, UnidentifiedImageError) else str(exc)
            print(f"    ! skipped {url}: {reason}")
            NOTES["photos missing or broken on the old site (left out)"].append(f"{unquote(url)}: {reason}")
            return None
    shutil.copyfile(webp, dest_dir / name)
    used.add(name)
    return name


class Files:
    """The uploads of one entry: photos as WebP next to its index.md, files at their old address."""

    def __init__(self, fetcher: Fetcher, dest: Path):
        self.fetcher, self.dest = fetcher, dest
        self.saved: dict[str, str | None] = {}

    def photo(self, url: str) -> str | None:
        if url not in self.saved:
            self.saved[url] = save_photo(self.fetcher, url, self.dest, set(self.saved.values()))
        return self.saved[url]

    def link(self, url: str) -> str | None:
        """Where a link to an upload should point, or None if the file is missing.

        Files (PDFs, audio) keep the address they had on the old site, public/uploads/...,
        so links to them from elsewhere keep working.
        """
        path = Path(unquote(urlparse(url).path))
        if path.suffix.lower() in PHOTO_TYPES:
            if not self._is_video(url):
                return f"./{name}" if (name := self.photo(url)) else None
            # a video uploaded under a photo's name: its .jpg address cannot play it
            target = self.dest / f"{slugify(path.stem, 60) or 'failas'}.mp4"
        else:
            target = (PUBLIC_DIR / path.relative_to("/")).resolve()
            if not target.is_relative_to(UPLOADS_DIR):  # the path comes from the old site's HTML
                NOTES["uploads with a path outside /uploads/ (left out)"].append(unquote(url))
                return None
        if url not in self.saved:
            self.saved[url] = self._copy(url, target)
        return self.saved[url]

    def _is_video(self, url: str) -> bool:
        try:
            return self.fetcher.get(url)[4:12] in (b"ftypisom", b"ftypmp41", b"ftypmp42")
        except FileNotFoundError:
            return False

    def _copy(self, url: str, target: Path) -> str | None:
        """Copies an upload to target and returns the link to it."""
        try:
            data = self.fetcher.get(url)
        except FileNotFoundError:
            NOTES["linked files missing on the old site (link removed, text kept)"].append(unquote(url))
            return None
        size = f"{len(data) / 2**20:.1f} MiB"
        if len(data) > MAX_FILE:
            NOTES["files over 100 MB (not copied, still linked to the old site)"].append(f"{unquote(url)} ({size})")
            return url
        if len(data) > LARGE_FILE:
            NOTES["files over 25 MiB (copied)"].append(f"{self.dest.name}: {unquote(url)} ({size})")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        if target.is_relative_to(PUBLIC_DIR):
            return quote(f"/{target.relative_to(PUBLIC_DIR).as_posix()}")
        return f"./{target.name}"


def relinker(files: Files, targets: dict[str, tuple[str, str]]):
    """Points links to the new site: wiki pages to their new URL, uploads to the local copy."""

    def relink(root: Tag) -> None:
        for link in root.find_all("a", href=True):
            url = urlparse(link["href"])
            if url.netloc not in HOSTS or url.path in ("", "/"):
                continue
            # a link that shows its own address gets a readable text instead
            bare = link.get_text(strip=True).removeprefix("http://").removeprefix("https://") in (
                f"{url.netloc}{url.path}",
                unquote(f"{url.netloc}{url.path}"),
            )
            if url.path.startswith("/uploads/"):
                if href := files.link(upload_url(url.path)):
                    link["href"] = href
                    if bare:
                        link.string = Path(unquote(url.path)).name
                    elif (
                        FILE_NAME_RE.fullmatch(text := link.get_text(strip=True))
                        and Path(text).suffix != Path(href).suffix
                    ):
                        link.string = Path(href).name  # robotika5.jpg is a video
                elif FILE_NAME_RE.fullmatch(link.get_text(strip=True)):
                    link.decompose()
                else:
                    link.unwrap()
            elif target := targets.get(wiki_name(link["href"]) or ""):
                link["href"] = target[0]
                if bare:
                    link.string = target[1]
            else:
                NOTES["links to old pages that were not imported (link removed, text kept)"].append(
                    f"{files.dest.name}: {unquote(link['href'])}"
                )
                link.unwrap()

    return relink


def frontmatter(data: dict) -> str:
    lines = ["---"]
    for key, value in data.items():
        if value in (None, "", []):
            continue
        if isinstance(value, list):
            lines.append(f"{key}:")
            for item in value:
                if isinstance(item, dict):
                    first, *rest = [(k, v) for k, v in item.items() if v]
                    lines.append(f"  - {first[0]}: {json.dumps(first[1], ensure_ascii=False)}")
                    lines += [f"    {k}: {json.dumps(v, ensure_ascii=False)}" for k, v in rest]
                else:
                    lines.append(f"  - {json.dumps(item, ensure_ascii=False)}")
        elif isinstance(value, date | int):
            lines.append(f"{key}: {value}")
        else:
            lines.append(f"{key}: {json.dumps(value, ensure_ascii=False)}")
    return "\n".join([*lines, "---", ""])


def write_entry(dest: Path, data: dict, body: str) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    body = body.strip()
    (dest / "index.md").write_text(frontmatter(data) + (f"\n{body}\n" if body else ""), encoding="utf-8")


def fresh_dir(path: Path) -> Path:
    if path.exists():
        shutil.rmtree(path)
    path.mkdir(parents=True)
    return path


@dataclass
class Entry:
    """A news post or page to write: where it goes, its front matter and the wiki pages it is made of."""

    dest: Path
    url: str
    data: dict
    sources: tuple[tuple[str, str | None], ...]
    start_at: str | None = None
    # the first paragraph became the title
    drop_first: bool = False
    # an upload on the old site to use as the photo (COVERS)
    cover: str | None = None


def unique(name: str, used: set[str]) -> str:
    candidate, n = name, 2
    while candidate in used:
        candidate, n = f"{name}-{n}", n + 1
    used.add(candidate)
    return candidate


def is_empty(fetcher: Fetcher, wiki_path: str) -> bool:
    body, photos = extract(fetcher.wikitext(wiki_path))
    return not body.strip() and not photos


def title_from_text(body: str) -> tuple[str, bool]:
    """A title for an untitled post: the first sentence of its first line, and whether that is all of
    the first paragraph (which then goes, so it is not shown twice)."""
    first = body.partition("\n\n")[0]
    line = clean_title(plain(first.split("\n")[0]))
    # a sentence ends after a word of 4+ letters, so "d.", "val." or "dr." do not end it
    sentence = re.match(r"(.{20,100}?[^\W\d_]{4}[.!?])\s", f"{line} ")
    if bold := re.match(r"\*\*(.{20,100}?)\*\*", first):  # a bold lead-in
        title = clean_title(plain(bold[1]))
    elif sentence or len(line) <= 90:
        title = sentence[1] if sentence else line
    else:
        title = line[:90].rsplit(" ", 1)[0].rstrip(",.;:–- ") + "…"
    title = re.sub(r"(?<=[^\W\d_]{4})\.$", "", title)
    return title or "Nuotraukos", "\n" not in first and title == re.sub(r"\.$", "", clean_title(plain(first)))


def plan_post(fetcher: Fetcher, wiki_path: str, published: date, title: str | None, used: set[str]) -> Entry:
    group = wiki_path.split("/")[0]
    body = extract(fetcher.wikitext(wiki_path))[0]
    title = title or clean_title(DATE_PREFIX_RE.sub("", title_of(fetcher.page(wiki_path), wiki_path)))
    drop_first = False
    if not re.search(r"[^\W\d_]", title):
        title, drop_first = title_from_text(body)
        if drop_first:
            body = body.partition("\n\n")[2]
    dest = NEWS_DIR / unique(f"{published}-{slugify(title, 50)}", used)
    data = {
        "title": title,
        "date": published,
        "category": FIXED_CATEGORY.get(group) or guess_category(title, body),
        "summary": summarize(body),
    }
    return Entry(dest, f"/naujienos/{dest.name}/", data, ((wiki_path, None),), drop_first=drop_first)


def plan_page(fetcher: Fetcher, spec: PageSpec) -> Entry:
    data = {"title": spec.title, "section": spec.section, "parent": spec.parent, "order": spec.order}
    if spec.summary is None:
        body = extract(fetcher.wikitext(spec.sources[0][0]))[0]
        if spec.start_at and spec.start_at in body:
            body = body[body.index(spec.start_at) :]
        data["summary"] = summarize(re.sub(r"^(#+ |\|).*$", "", body, flags=re.M))  # no heading or table
    else:
        data["summary"] = spec.summary
    url = "/" + "".join(f"{part}/" for part in (spec.section, spec.parent, spec.slug) if part)
    return Entry(PAGES_DIR / spec.slug, url, data, spec.sources, spec.start_at, cover=COVERS.get(spec.slug))


def plan(fetcher: Fetcher, wiki_pages: list[str]) -> tuple[list[Entry], dict[str, tuple[str, str]], dict[str, str]]:
    """Decide what every wiki page becomes: entries to write, link targets (URL, title) and skipped pages."""
    parents = {spec.slug: spec for spec in PAGES}
    specs = [*PAGES]
    for order, (parent, wiki_path, slug, title) in enumerate(SUBPAGES, 1):
        title = title or title_of(fetcher.page(wiki_path), wiki_path)
        section = parents[parent].section
        specs.append(
            PageSpec(slug, title, section, order, None, ((wiki_path, None),), SUBPAGE_START.get(wiki_path), parent)
        )
    claimed = {wiki_path for spec in specs for wiki_path, _ in spec.sources}
    group_parent = {spec.sources[0][0].split("/")[0]: spec for spec in PAGES}

    entries: list[Entry] = []
    targets: dict[str, tuple[str, str]] = {}
    skipped: dict[str, str] = {}
    used_news: set[str] = set()
    for wiki_path in wiki_pages:
        group, name = wiki_path.split("/")
        if wiki_path in claimed:
            continue
        if group in SYSTEM_GROUPS or name in SYSTEM_PAGES:
            skipped[wiki_path] = "wiki system page"
        elif wiki_path in SKIP:
            skipped[wiki_path] = SKIP[wiki_path]
        elif wiki_path in ALIASES:
            skipped[wiki_path] = f"earlier copy of {ALIASES[wiki_path]} (same text and photos), its URL leads there"
        elif group == "Naujienos" and not DATE_RE.match(name):
            skipped[wiki_path] = "news archive (generated list of posts), replaced by /naujienos/"
            targets[wiki_path] = ("/naujienos/", "Naujienos")
        elif is_empty(fetcher, wiki_path):
            skipped[wiki_path] = "empty page"
        elif (group in NEWS_GROUPS and (m := DATE_RE.match(name))) or wiki_path in NEWS_EXTRA:
            published, title = NEWS_EXTRA.get(wiki_path) or (date(*map(int, m.groups())), None)
            entries.append(plan_post(fetcher, wiki_path, published, title, used_news))
        elif parent := group_parent.get(group):
            title = title_of(fetcher.page(wiki_path), wiki_path)
            specs.append(
                PageSpec(slugify(title, 50), title, parent.section, 100, None, ((wiki_path, None),), None, parent.slug)
            )
            NOTES["pages without a SUBPAGES entry (imported with a generated slug and title)"].append(wiki_path)
        else:
            skipped[wiki_path] = "no rule for this group: add it to PAGES or SUBPAGES"

    slugs = [spec.slug for spec in specs]
    if duplicates := {slug for slug in slugs if slugs.count(slug) > 1}:
        raise SystemExit(f"duplicate page slugs: {duplicates}")
    entries += [plan_page(fetcher, spec) for spec in specs]
    for entry in entries:
        for wiki_path, _ in entry.sources:
            targets[wiki_path] = (entry.url, entry.data["title"])
    targets |= {alias: targets[original] for alias, original in ALIASES.items()}
    return entries, targets, skipped


def write(fetcher: Fetcher, entry: Entry, targets: dict[str, tuple[str, str]]) -> dict[str, str | None]:
    """Write one entry with its photos and files; returns the uploads it saved (URL -> name)."""
    dest = fresh_dir(entry.dest)
    files = Files(fetcher, dest)
    bodies, photos = [], []
    for wiki_path, heading in entry.sources:
        body, found = extract(fetcher.wikitext(wiki_path), relinker(files, targets))
        for photo in found:
            if photo.marker:
                name = files.photo(photo.url)
                body = body.replace(photo.marker, f"![{photo.caption}](./{name})" if name else "")
        if entry.start_at and entry.start_at in body:
            body = body[body.index(entry.start_at) :]
        if entry.drop_first:
            body = body.partition("\n\n")[2]
        bodies.append(f"## {heading}\n\n{body}" if heading else body)
        photos += [(name, p.caption) for p in found if not p.marker and (name := files.photo(p.url))]
    data = dict(entry.data)
    if entry.dest.parent == NEWS_DIR:
        names = list(dict.fromkeys(f"./{name}" for name, _ in photos))
        data |= {"cover": names[0] if names else None, "gallery": names[1:]}
    else:
        if entry.cover and (name := files.photo(f"{BASE}/uploads/{quote(entry.cover)}")):
            data["cover"] = f"./{name}"
        unique_photos = dict(reversed(photos))  # first caption wins
        data["gallery"] = [
            {"image": f"./{name}", "caption": unique_photos[name]} for name in dict.fromkeys(n for n, _ in photos)
        ]
    write_entry(dest, data, "\n".join(bodies))
    return files.saved


def import_assets(fetcher: Fetcher) -> None:
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    save_photo(fetcher, f"{BASE}/uploads/Naujienos/{quote('Sargeliai logotipas.jpg')}", ASSETS_DIR, set(), "logo")
    # the hero spans the full width of large screens
    save_photo(fetcher, f"{BASE}/uploads/Naujienos/ezeras1.jpg", ASSETS_DIR, set(), "hero", max_side=2048)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--cache", type=Path, default=ROOT / ".cache/pmwiki")
    args = parser.parse_args()
    fetcher = Fetcher(args.cache)
    import_assets(fetcher)
    wiki_pages = discover(fetcher)
    entries, targets, skipped = plan(fetcher, wiki_pages)
    totals = [0, 0, 0]
    # Old addresses and where they lead now: pages, group start pages ("/Gamta" is
    # "/Gamta/Gamta" or "/Gamta/HomePage" on the old wiki), and photos: to the post or
    # page that shows them. Files keep their old address, so they need no entry.
    urls = {f"/{k}": v[0] for k, v in targets.items()}
    for group in {k.split("/")[0] for k in targets}:
        if home := targets.get(f"{group}/{group}") or targets.get(f"{group}/HomePage"):
            urls.setdefault(f"/{group}", home[0])
    for entry in sorted(entries, key=lambda e: str(e.dest)):
        for url, name in write(fetcher, entry, targets).items():
            if name and not name.startswith(("http", "/")):
                old = unquote(urlparse(url).path)
                urls.setdefault(old, entry.url + name.removeprefix("./") if name.startswith("./") else entry.url)
        files = [f for f in entry.dest.iterdir() if f.name != "index.md"]
        photos = sum(f.suffix == ".webp" for f in files)
        totals = [totals[0] + photos, totals[1] + len(files) - photos, totals[2] + sum(f.stat().st_size for f in files)]
        print(f"  {entry.url}  ({photos} photos, {len(files) - photos} files)")
    URL_MAP.write_text(
        json.dumps(dict(sorted(urls.items())), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    news = sum(1 for e in entries if e.dest.parent == NEWS_DIR)
    print(f"\n{len(wiki_pages)} wiki pages: {news} news posts, {len(entries) - news} pages, {len(skipped)} skipped")
    print(f"{totals[0]} photos, {totals[1]} other files, {totals[2] / 2**20:.0f} MiB")
    for wiki_path, reason in skipped.items():
        print(f"  skipped {wiki_path}: {reason}")
    for title, lines in NOTES.items():
        print(f"\n{title}:")
        for line in sorted(set(lines)):
            print(f"  {line}")


if __name__ == "__main__":
    main()
