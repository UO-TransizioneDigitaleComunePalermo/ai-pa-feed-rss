import html
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

BASE_URL = "https://transizionedigitale.gitbook.io/ai-pa"
SITEMAP_URL = f"{BASE_URL}/sitemap-pages.xml"
LLMS_URL = f"{BASE_URL}/llms.txt"
OUTPUT_FILE = "albero.html"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AI-PA-Sitemap-Bot/1.1",
    "Accept-Language": "it-IT,it;q=0.9,en;q=0.8",
}


def get_lastmod_map():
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
        print(f"Avviso sitemap-pages.xml: {e}")
    return dates


def normalize_href(href):
    href = href.strip()
    if href.startswith("/"):
        full = "https://transizionedigitale.gitbook.io" + href
    elif href.startswith("http"):
        full = href
    else:
        full = urljoin(BASE_URL + "/", href)
    parsed = urlparse(full)
    clean = f"{parsed.scheme}://{parsed.netloc}{parsed.path}".rstrip("/")
    return re.sub(r"\.md$", "", clean)


def find_sidebar_toc(soup):
    toc = soup.find(attrs={"data-testid": re.compile(r"table-of-contents|toc|sidebar", re.I)})
    if toc:
        return toc
    best_node = None
    best_count = 0
    for node in soup.find_all(["aside", "nav"]):
        links = node.find_all("a", href=True)
        internal = [a for a in links if "/ai-pa" in normalize_href(a["href"])]
        if len(internal) > best_count:
            best_count = len(internal)
            best_node = node
    return best_node if best_count >= 3 else None


def render_ul_from_dom(ul_tag, dates, is_root=False):
    items_html = []
    for li in ul_tag.find_all("li", recursive=False):
        direct_link = None
        for a in li.find_all("a", href=True):
            if a.find_parent("li") == li:
                direct_link = a
                break

        sub_uls = [u for u in li.find_all("ul") if u.find_parent("li") == li]
        parts = []

        if direct_link:
            title = " ".join(direct_link.get_text(" ", strip=True).split())
            url = normalize_href(direct_link["href"])
            if "gitbook.com" in url and "gitbook.io" not in url:
                continue
            lastmod = dates.get(url, "")
            badge = f" <span class='date'>({lastmod})</span>" if lastmod else ""
            parts.append(
                f"<a href='{html.escape(url)}' target='_blank' rel='noopener'>{html.escape(title)}</a>{badge}"
            )
        else:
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


def extract_from_sidebar(dates):
    try:
        resp = requests.get(BASE_URL, headers=HEADERS, timeout=30)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html.parser")
        toc = find_sidebar_toc(soup)
        if not toc:
            return ""

        clean_top_uls = []
        for ul in toc.find_all("ul"):
            parent_ul = ul.find_parent("ul")
            if parent_ul is None or parent_ul not in toc.descendants:
                clean_top_uls.append(ul)

        blocks = []
        for ul in clean_top_uls:
            prev = ul.find_previous_sibling(["div", "h2", "h3", "h4", "h5", "p", "header"])
            if prev and not prev.find("a"):
                g_text = " ".join(prev.get_text(" ", strip=True).split())
                if g_text:
                    blocks.append(f"<h2 class='section-title'>{html.escape(g_text)}</h2>")
            rendered = render_ul_from_dom(ul, dates, is_root=True)
            if rendered:
                blocks.append(rendered)
        return "\n".join(blocks)
    except Exception as e:
        print(f"Avviso sidebar HTML: {e}")
        return ""


def extract_from_llms(dates):
    resp = requests.get(LLMS_URL, headers=HEADERS, timeout=30)
    resp.raise_for_status()
    out = []
    indent_stack = []

    def close_lists(target=0):
        while len(indent_stack) > target:
            indent_stack.pop()
            out.append("</li></ul>")

    link_re = re.compile(r"^(\s*)[-*]\s+\[([^\]]+)\]\(([^)]+)\)")
    heading_re = re.compile(r"^(#{2,4})\s+(.+)$")

    for raw in resp.text.splitlines():
        line = raw.rstrip()
        if not line:
            continue
        hm = heading_re.match(line)
        if hm:
            close_lists(0)
            out.append(f"<h2 class='section-title'>{html.escape(hm.group(2).strip())}</h2>")
            continue
        lm = link_re.match(line)
        if lm:
            spaces = len(lm.group(1).replace("\t", "  "))
            depth = (spaces // 2) + 1
            title = html.escape(lm.group(2).strip())
            url = normalize_href(lm.group(3))
            lastmod = dates.get(url, "")
            badge = f" <span class='date'>({lastmod})</span>" if lastmod else ""

            if not indent_stack:
                indent_stack.append(depth)
                out.append("<ul class='root'><li>")
            elif depth > indent_stack[-1]:
                indent_stack.append(depth)
                out.append("<ul><li>")
            elif depth == indent_stack[-1]:
                out.append("</li><li>")
            else:
                while len(indent_stack) > 1 and indent_stack[-1] > depth:
                    indent_stack.pop()
                    out.append("</li></ul>")
                out.append("</li><li>")
            out.append(f"<a href='{html.escape(url)}' target='_blank' rel='noopener'>{title}</a>{badge}")

    close_lists(0)
    return "\n".join(out)


def build_page():
    dates = get_lastmod_map()
    source_label = "menu di navigazione di GitBook"
    tree_html = extract_from_sidebar(dates)

    if not tree_html.strip():
        print("Menu HTML non disponibile staticamente, uso llms.txt come fallback...")
        source_label = "indice GitBook (llms.txt)"
        tree_html = extract_from_llms(dates)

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
    .section-title {{ margin-top: 1.6rem; margin-bottom: 0.4rem; color: #111827; font-size: 1.05rem; font-weight: 700; border-left: 4px solid #2563eb; padding-left: 0.6rem; }}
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
  <div class="meta">Struttura estratta da {source_label} • Ultimo aggiornamento: {now_str}</div>
  {tree_html}
</body>
</html>
"""
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        f.write(page)
    print(f"Generato {OUTPUT_FILE} con successo.")


if __name__ == "__main__":
    build_page()
