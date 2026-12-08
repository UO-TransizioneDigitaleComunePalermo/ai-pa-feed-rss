import html
import re
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

BASE_URL = "https://transizionedigitale.gitbook.io/ai-pa"
LLMS_URL = f"{BASE_URL}/llms.txt"
SITEMAP_URL = f"{BASE_URL}/sitemap-pages.xml"
OUTPUT_FILE = "albero.html"


def fetch_text(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (AI-PA-Sitemap-Bot)"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read().decode("utf-8")


def get_lastmod_map() -> dict:
    """Estrae le date <lastmod> da sitemap-pages.xml indicizzate per URL."""
    dates = {}
    try:
        xml_text = fetch_text(SITEMAP_URL)
        root = ET.fromstring(xml_text)
        ns = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
        for url_el in root.findall("sm:url", ns):
            loc = url_el.find("sm:loc", ns)
            lastmod = url_el.find("sm:lastmod", ns)
            if loc is not None and loc.text:
                clean_url = loc.text.strip().rstrip("/")
                dates[clean_url] = lastmod.text.strip()[:10] if (lastmod is not None and lastmod.text) else ""
    except Exception as e:
        print(f"Avviso: impossibile leggere sitemap-pages.xml ({e})")
    return dates


def normalize_url(href: str) -> str:
    href = href.strip()
    if href.startswith("/"):
        href = "https://transizionedigitale.gitbook.io" + href
    elif not href.startswith("http"):
        href = f"{BASE_URL}/{href.lstrip('./')}"
    # Rimuove eventuale estensione .md che GitBook inserisce in alcuni llms.txt
    href = re.sub(r"\.md$", "", href)
    return href.rstrip("/")


def parse_llms_to_html(llms_text: str, dates: dict) -> str:
    """Converte la struttura gerarchica di llms.txt mantenendo l'ordine esatto di GitBook."""
    lines = llms_text.splitlines()
    out = []
    indent_stack = []

    def close_lists(target_depth=0):
        while len(indent_stack) > target_depth:
            indent_stack.pop()
            out.append("</li></ul>")

    link_re = re.compile(r"^(\s*)[-*]\s+\[([^\]]+)\]\(([^)]+)\)(.*)$")
    heading_re
