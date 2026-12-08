import html
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup, Tag

BASE_URL = "https://transizionedigitale.gitbook.io/ai-pa"
SITEMAP_URL = f"{BASE_URL}/sitemap-pages.xml"
LLMS_URL = f"{BASE_URL}/llms.txt"
OUTPUT_FILE = "albero.html"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AI-PA-Sitemap-Bot/1.0",
    "Accept-Language": "it-IT,it;q=0.9,en;q=0.8",
}


def get_lastmod_map() -> dict:
    """Estrae le date <lastmod> da sitemap-pages.xml indicizzate per URL normalizzato."""
    dates = {}
    try:
        resp = requests.get(SITEMAP_URL, headers=HEADERS, timeout=30)
        resp.raise_for_status()
        root = ET.fromstring(resp.text)
        ns = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
        for url_el in root.findall("sm:url", ns):
            loc = url_el.find("sm:loc", ns)
            lastmod = url_el.find("sm:lastmod", ns)
            if loc is not None and loc.text:
                clean = loc.text.strip().rstrip("/")
                dates[clean] = (
                    lastmod.text.strip()[:10]
                    if (lastmod is not None and lastmod.text)
                    else ""
                )
    except Exception as e:
        print(f"Avviso: impossibile leggere sitemap-pages.xml ({e})")
    return dates


def normalize_href(href: str) -> str:
    """Converte link relativi del menu GitBook in URL assoluti puliti."""
    full = urljoin(BASE_URL + "/", href.strip())
    parsed = urlparse(full)
    clean = f"{parsed.scheme}://{parsed.netloc}{parsed.path}".rstrip("/")
    return re.sub(r"\.md$", "", clean)


def find_sidebar_toc(soup: BeautifulSoup) -> Tag | None:
    """Individua il contenitore del menu laterale (Table of Contents) di GitBook."""
    # GitBook v2/v3 usa data-testid="table-of-contents" oppure un <aside> con liste annidate
    toc = soup.find(attrs={"data-testid": re.compile(r"table-of-contents|toc", re.I)})
    if toc:
        return toc

    for aside in soup.find_all(["aside", "nav"]):
        links = aside.find_all("a", href=True)
        # Il menu principale della documentazione è quello con più link interni a /ai-pa
        internal = [a for a in links if "/ai-pa" in normalize_href(a["href"])]
        if len(internal) >= 5:
            return aside
    return None


def render_ul_from_dom(ul_tag: Tag, dates: dict, is_root: bool = False) -> str:
    """Ricostruisce ricorsivamente i livelli <ul> / <li> esattamente come nel DOM di GitBook."""
    items_html = []

    for li in ul_tag.find_all("li", recursive=False):
        # Cerca eventuale titolo di gruppo (GitBook usa spesso div/h5/span prima di una sottolista)
        direct_link = None
        for child in li.find_all("a", href=True):
            # Assicura che il link appartenga a questo <li> e non a un <ul> figlio
            if child.find_parent("li") == li:
                direct_link = child
                break

        sub_uls = [u for u in li.find_all("ul") if u.find_parent("li") == li]

        parts = []
        if direct_link:
            title = " ".join(direct_link.get_text(" ", strip=True).split())
            url = normalize_href(direct_link["href"])
            # Ignora link di servizio tipo "Powered by GitBook"
            if "gitbook.com" in url and "gitbook.io" not in url:
                continue
            lastmod = dates.get(url, "")
            date_badge = f" <span class='date'>({lastmod})</span>" if lastmod else ""
            parts.append(
                f"<a href='{html.escape(url)}' target='_blank' rel='noopener'>{html.escape(title)}</a>{date_badge}"
            )
        else:
            # È un'intestazione di Gruppo senza link (es. titolo di sezione nella sidebar)
            clone = BeautifulSoup(str(li), "html.parser")
            for u in clone.find_all("ul"):
                u.decompose()
            group_title = " ".join(clone.get_text(" ", strip=True).split())
            if group_title:
                parts.append(f"<div class='section-title'>{html.escape(group_title)}</div>")

        for sub_ul in sub_uls:
            sub_rendered = render_ul_from_dom(sub_ul, dates, is_root=False)
            if sub_rendered:
                parts.append(sub_rendered)

        if parts:
            items_html.append(f"<li>{''.join(parts)}</li>")

    if not items_html:
        return ""
    cls = " class='root'" if is_root else ""
    return f"<ul{cls}>\n" + "\n".join(items_html) + "\n</ul>"


def extract_tree_from_sidebar(dates: dict) -> str:
    """Legge l'HTML reale di GitBook ed estrae il menu laterale mantenendo gruppi e gerarchia."""
    resp = requests.get(BASE_URL, headers=HEADERS, timeout=30)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")

    toc = find_sidebar_toc(soup)
    if not toc:
        return ""

    # Trova tutte le liste <ul> di primo livello dentro la sidebar (non annidate dentro altri <ul>)
    top_uls = [
        ul for ul in toc.find_all("ul") if not ul.find_parent("ul", attrs=None) or toc not in ul.find_parent("ul").parents
    ]
    # Filtro sicuro: un top_ul non ha alcun antenato <ul> dentro `toc`
    clean_top_uls = []
    for ul in toc.find_all("ul"):
        parent_ul = ul.find_parent("ul")
        if parent_ul is None or not (parent_ul in toc.descendants):
            clean_top_uls.append(ul)

    blocks = []
    for ul in clean_top_uls:
        # Verifica se subito prima del <ul> c'è un titolo di gruppo nel DOM di GitBook
        prev = ul.find_previous_sibling(["div", "h2", "h3", "h4", "h5", "p", "header"])
        if prev and not prev.find("a"):
            g_text = " ".join(prev.get_text(" ", strip=True).split())
            if g_text:
                blocks.append(f"<h2 class='section-title'>{html.escape(g_text)}</h2>")

        rendered = render_ul_from_dom(ul, dates, is_root=True)
        if rendered:
            blocks.append(rendered)

    return "\n".join(blocks)


def build_page():
    dates = get_lastmod_map()
    tree_html = extract_tree_from_sidebar(dates)

    if not tree_html.strip():
        raise RuntimeError(
            "Impossibile individuare il menu laterale nell'HTML di GitBook."
        )

    now_str = datetime.now(timezone.utc).strftime("%d/%m/%Y %H:%M UTC")

    page = f"""<!DOCTYPE html>
<html lang="it">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Mappa del sito — AI nella PA</title>
  <style>
    body {{ font-family: system-ui, -apple-system, sans-serif; max-width: 940px; margin: 2rem auto; padding: 0 1.2rem; line-height: 1.65; color: #1f2937; }}
    h1 {{ border-bottom: 2px solid #e5e7eb; padding-bottom: 0.5rem; margin-bottom: 0.25rem; }}
    .meta {{ font-size: 0.85rem; color: #6b7280; margin-bottom: 1.8rem; }}
    .section-title {{ margin-top: 1.6rem; margin-bottom: 0.4rem; color: #111827; font-size: 1.05rem; font-weight: 700; text-transform: uppercase; letter-spacing: 0.03em; border-left: 4px solid #2563eb; padding-left: 0.6rem; }}
    ul {{ list-style-type: none; padding-left: 1.4rem; border-left: 1px solid #d1d5db; margin: 0.25rem 0; }}
    ul.root {{ border-left: none; padding-left: 0.2rem; }}
    li {{ margin: 0.35rem 0; }}
    a {{ color: #2563eb; text-decoration: none; font-weight: 500; }}
    a:hover {{ text-decoration: underline; }}
    .date {{ font-size: 0.8rem; color: #6b7280; margin-left: 0.4rem; font-weight: normal; }}
  </style>
</head>
<body>
  <h1>Albero delle pagine — AI nella PA</h1>
  <div class="meta">Struttura estratta dal menu di navigazione di GitBook • Ultimo aggiornamento: {now_str}</div>
  {tree_html}
</body>
</html>
"""
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        f.write(page)
    print(f"Generato {OUTPUT_FILE} con successo.")


if __name__ == "__main__":
    build_page()
