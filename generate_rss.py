import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from bs4 import BeautifulSoup
from feedgen.feed import FeedGenerator

BASE_URL = "https://transizionedigitale.gitbook.io/ai-pa"
SITEMAP_CANDIDATES = [
    f"{BASE_URL}/sitemap-pages.xml",
    f"{BASE_URL}/sitemap.xml"
]
OUTPUT_FILE = "feed.xml"
MAX_ITEMS = 30

def fetch_url(url: str) -> bytes:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (compatible; GitHubActions-RSSBot/1.0)"
        }
    )
    with urllib.request.urlopen(req, timeout=20) as response:
        return response.read()

def get_sitemap_urls() -> list[tuple[str, str]]:
    xml_data = None
    for sm_url in SITEMAP_CANDIDATES:
        try:
            xml_data = fetch_url(sm_url)
            break
        except Exception:
            continue

    if not xml_data:
        raise RuntimeError(f"Nessuna sitemap trovata per {BASE_URL}")

    root = ET.fromstring(xml_data)
    ns = {"ns": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    pages = []

    for url_elem in root.findall("ns:url", ns):
        loc_elem = url_elem.find("ns:loc", ns)
        if loc_elem is None or not loc_elem.text:
            continue

        loc = loc_elem.text.strip()
        lastmod_elem = url_elem.find("ns:lastmod", ns)
        lastmod = (
            lastmod_elem.text.strip()
            if (lastmod_elem is not None and lastmod_elem.text)
            else datetime.now(timezone.utc).isoformat()
        )
        pages.append((loc, lastmod))

    pages.sort(key=lambda x: x[1], reverse=True)
    return pages[:MAX_ITEMS]

def extract_page_metadata(url: str) -> tuple[str, str]:
    fallback_title = url.rstrip("/").split("/")[-1].replace("-", " ").capitalize() or BASE_URL
    try:
        html = fetch_url(url)
        soup = BeautifulSoup(html, "html.parser")

        title = fallback_title
        if soup.title and soup.title.string:
            title = soup.title.string.strip()

        description = ""
        meta_desc = soup.find("meta", attrs={"name": "description"})
        if meta_desc and meta_desc.get("content"):
            description = meta_desc["content"].strip()

        return title, description
    except Exception:
        return fallback_title, ""

def build_rss() -> None:
    fg = FeedGenerator()
    fg.id(BASE_URL)
    fg.title("AI nella PA - Aggiornamenti")
    fg.link(href=BASE_URL, rel="alternate")
    fg.description("Feed RSS automatico generato dalla sitemap di transizionedigitale.gitbook.io/ai-pa")
    fg.language("it")

    pages = get_sitemap_urls()

    for loc, lastmod in pages:
        title, description = extract_page_metadata(loc)
        fe = fg.add_entry()
        fe.id(loc)
        fe.title(title)
        fe.link(href=loc)
        if description:
            fe.summary(description)

        try:
            dt = datetime.fromisoformat(lastmod.replace("Z", "+00:00"))
        except ValueError:
            dt = datetime.now(timezone.utc)

        fe.pubDate(dt)
        fe.updated(dt)

    fg.rss_file(OUTPUT_FILE, pretty=True)
    print(f"Generato {OUTPUT_FILE} con {len(pages)} voci.")

if __name__ == "__main__":
    build_rss()
