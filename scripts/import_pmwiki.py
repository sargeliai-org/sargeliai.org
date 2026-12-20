#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = ["beautifulsoup4>=4.12", "markdownify>=0.13", "pillow>=11"]
# ///
"""Import news posts and overview pages from the old PmWiki site into Astro content.

    scripts/import_pmwiki.py [--news 10] [--cache .cache/pmwiki]

Everything fetched is cached, so re-runs are offline and cheap. Fetched data is
untrusted: it is only parsed (BeautifulSoup, Pillow), never executed.

Photos are re-encoded as WebP (max 2048 px, EXIF orientation applied, all
metadata dropped, so no camera serials or GPS positions are published).
"""

import argparse
import hashlib
import io
import json
import re
import shutil
import time
import urllib.request
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse

from bs4 import BeautifulSoup, NavigableString, Tag
from markdownify import markdownify
from PIL import Image, ImageOps

BASE = "https://sargeliai.org"
ROOT = Path(__file__).resolve().parent.parent
NEWS_DIR = ROOT / "src/content/naujienos"
PAGES_DIR = ROOT / "src/content/puslapiai"
ASSETS_DIR = ROOT / "src/assets"

MAX_SIDE = 2048
QUALITY = 82
LT_ASCII = str.maketrans("ąčęėįšųūžĄČĘĖĮŠŲŪŽ", "aceeisuuzACEEISUUZ")
THUMB_RE = re.compile(r"^th\d+---[0-9a-f]*--(.+)\.jpg$")
FILE_INFO_RE = re.compile(r"^.+\.\w{3,4}: \d+x\d+")


@dataclass(frozen=True)
class PageSpec:
    slug: str
    title: str
    section: str | None
    order: int
    summary: str
    # (wiki page, heading to insert above it); merged in order
    sources: tuple[tuple[str, str | None], ...]
    # drop everything before this text (leftover wiki navigation)
    start_at: str | None = None


VDC = "SargeliųBendruomenėsCentrasVaikųDienosCentrasVDCIrNeįgaliųjųReabilitacijosCentrasNRC"
NRC = "SargeliųNeįgaliųjųReabilitacijosCentras"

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


class Fetcher:
    def __init__(self, cache: Path):
        self.cache = cache
        cache.mkdir(parents=True, exist_ok=True)

    def get(self, url: str) -> bytes:
        path = self.cache / hashlib.sha256(url.encode()).hexdigest()[:32]
        if not path.exists():
            req = urllib.request.Request(url, headers={"User-Agent": "sargeliai-migration/1.0"})
            with urllib.request.urlopen(req, timeout=60) as response:
                path.write_bytes(response.read())
            time.sleep(0.2)
        return path.read_bytes()

    def wikitext(self, wiki_path: str) -> Tag:
        soup = BeautifulSoup(self.get(page_url(wiki_path)), "html.parser")
        node = soup.find("div", id="wikitext")
        if node is None:
            raise ValueError(f"no #wikitext on {wiki_path}")
        return node


@dataclass
class Photo:
    url: str
    caption: str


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
    text = caption.get_text(" ", strip=True) if caption else ""
    if not text:
        title = img.get("title") or img.get("alt") or ""
        text = "" if FILE_INFO_RE.match(title) else title.split(" / ")[0].strip()
    return TRANSLATIONS.get(text, text)


def extract(root: Tag) -> tuple[str, list[Photo]]:
    """Split a #wikitext node into Markdown body text and the photos it shows."""
    for hidden in root.select(
        "div[style*='display: none'], div[style*='display:none'], a.createlink, a.createlinktext"
    ):
        hidden.decompose()
    if archive := root.find(string=re.compile("įrašų archyvai")):
        block = archive.find_parent("div")
        if (hr := block.find_previous_sibling("hr")) is not None:
            hr.decompose()
        block.decompose()

    photos: list[Photo] = []
    for img in root.find_all("img"):
        url, caption = original_url(img), caption_for(img)
        if url and "logo" not in f"{url} {caption}".lower() and all(p.url != url for p in photos):
            photos.append(Photo(url, caption))
    for node in root.select("span.thumblist, table.thumbtable, div.imgcaption, div.frame, img"):
        if not node.decomposed:
            node.decompose()

    for anchor in root.find_all("a", href=False):
        anchor.decompose()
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

    md = markdownify(str(root), heading_style="ATX", bullets="-", newline_style="BACKSLASH")
    return tidy_markdown(md), photos


LIST_ITEM_RE = re.compile(r"^\s*(?:[•·]\s*|\d+\.\s+)")


def tidy_markdown(md: str) -> str:
    out: list[str] = []
    for raw in md.splitlines():
        line = raw.rstrip()
        if line.strip("* ") in {"Įrašų nėra.", "\\"} or re.fullmatch(r"#+", line.strip()):
            continue
        if LIST_ITEM_RE.match(line):
            line = re.sub(r"^\s*[•·]\s*", "- ", line).rstrip("\\").rstrip()
            if out and out[-1]:
                out[-1] = out[-1].rstrip("\\").rstrip()
                if not LIST_ITEM_RE.match(out[-1]) and not out[-1].startswith("- "):
                    out.append("")
        out.append(line.lstrip() if line.lstrip().startswith(("#", "-")) else line)
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()
    return re.sub(r"\\\n\n", "\n\n", text) + "\n"


def summarize(md: str, limit: int = 180) -> str:
    for para in md.split("\n\n"):
        text = re.sub(r"[\\*_#>\[\]]|\(http[^)]*\)", "", para).replace("\n", " ").strip()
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


def save_photo(fetcher: Fetcher, url: str, dest_dir: Path, used: set[str], stem: str | None = None) -> str | None:
    stem = stem or slugify(Path(unquote(urlparse(url).path)).stem.removesuffix(".jpg"), 50) or "nuotrauka"
    name, n = f"{stem}.webp", 2
    while name in used:
        name, n = f"{stem}-{n}.webp", n + 1
    try:
        data = fetcher.get(url)
        with Image.open(io.BytesIO(data)) as raw:
            img = ImageOps.exif_transpose(raw)
            img = img.convert("RGBA" if img.mode in ("RGBA", "LA", "P") else "RGB")
            img.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)
            img.save(dest_dir / name, "WEBP", quality=QUALITY, method=6)
    except Exception as exc:  # broken uploads exist on the old site; skip them
        print(f"    ! skipped {url}: {exc}")
        return None
    used.add(name)
    return name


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
    (dest / "index.md").write_text(frontmatter(data) + "\n" + body, encoding="utf-8")


def fresh_dir(path: Path) -> Path:
    if path.exists():
        shutil.rmtree(path)
    path.mkdir(parents=True)
    return path


def import_news(fetcher: Fetcher, count: int) -> None:
    index = BeautifulSoup(fetcher.get(page_url("Naujienos/Naujienos")), "html.parser")
    for h2 in index.select("div.fpltemplate h2")[:count]:
        page_id = h2.find("a", id=True)["id"].removeprefix("a")
        title = clean_title(h2.get_text(" "))
        published = date.fromisoformat(page_id[:10])
        body, photos = extract(fetcher.wikitext(f"Naujienos/{page_id}"))
        dest = fresh_dir(NEWS_DIR / f"{published}-{slugify(title, 50)}")
        used: set[str] = set()
        files = [f"./{name}" for p in photos if (name := save_photo(fetcher, p.url, dest, used))]
        write_entry(
            dest,
            {
                "title": title,
                "date": published,
                "category": guess_category(title, body),
                "summary": summarize(body),
                "cover": files[0] if files else None,
                "gallery": files[1:],
            },
            body,
        )
        print(f"  news  {dest.name}  ({len(files)} photos)")


def import_pages(fetcher: Fetcher) -> None:
    for spec in PAGES:
        dest = fresh_dir(PAGES_DIR / spec.slug)
        bodies, gallery, used = [], [], set()
        for wiki_path, heading in spec.sources:
            body, photos = extract(fetcher.wikitext(wiki_path))
            if spec.start_at and spec.start_at in body:
                body = body[body.index(spec.start_at) :]
            bodies.append(f"## {heading}\n\n{body}" if heading else body)
            for p in photos:
                if name := save_photo(fetcher, p.url, dest, used):
                    gallery.append({"image": f"./{name}", "caption": p.caption})
        write_entry(
            dest,
            {
                "title": spec.title,
                "section": spec.section,
                "order": spec.order,
                "summary": spec.summary,
                "gallery": gallery,
            },
            "\n".join(bodies),
        )
        captions = ", ".join(g["caption"] for g in gallery if g["caption"])
        print(f"  page  {spec.slug}  ({len(gallery)} photos){'  captions: ' + captions if captions else ''}")


def import_assets(fetcher: Fetcher) -> None:
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    save_photo(fetcher, f"{BASE}/uploads/Naujienos/{quote('Sargeliai logotipas.jpg')}", ASSETS_DIR, set(), "logo")
    save_photo(fetcher, f"{BASE}/uploads/Gamta/pravirsulis.jpg", ASSETS_DIR, set(), "hero")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--news", type=int, default=10, help="how many of the newest posts to import")
    parser.add_argument("--cache", type=Path, default=ROOT / ".cache/pmwiki")
    args = parser.parse_args()
    fetcher = Fetcher(args.cache)
    import_assets(fetcher)
    import_news(fetcher, args.news)
    import_pages(fetcher)


if __name__ == "__main__":
    main()
