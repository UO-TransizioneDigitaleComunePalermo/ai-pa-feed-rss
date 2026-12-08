import html
import re
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

BASE_URL = "https://transizionedigitale.gitbook.io/ai-pa"
LLMS_URL = f"{BASE_URL}/llms.txt"
SITEMAP_URL = f"{BASE_URL}/sitemap-pages.xml"
OUTPUT_FILE = "sitemap.html"  # puoi cambiarlo in "albero.html" se vuoi sovrascrivere quello attuale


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
    indent_stack = []  # tiene traccia dei livelli di annidamento <ul>

    def close_lists(target_depth=0):
        while len(indent_stack) > target_depth:
            indent_stack.pop()
            out.append("</li></ul>")

    link_re = re.compile(r"^(\s*)[-*]\s+\[([^\]]+)\]\(([^)]+)\)(.*)$")
    heading_re = re.compile(r"^(#{2,4})\s+(.+)$")

    for raw_line in lines:
        line = raw_line.rstrip()
        if not line:
            continue

        # Sezioni / Gruppi di GitBook (es. ## Normativa)
        h_match = heading_re.match(line)
        if h_match:
            close_lists(0)
            level = len(h_match.group(1))
            title = html.escape(h_match.group(2).strip())
            tag = "h2" if level == 2 else "h3"
            out.append(f"<{tag} class='section-title'>{title}</{tag}>")
            continue

        # Voci dell'albero (es. - [Titolo pagina](url))
        l_match = link_re.match(line)
        if l_match:
            spaces = len(l_match.group(1).replace("\t", "  "))
            depth = (spaces // 2) + 1
            title = html.escape(l_match.group(2).strip())
            url = normalize_url(l_match.group(3))
            lastmod = dates.get(url, "")
            date_html = f" <span class='date'>({lastmod})</span>" if lastmod else ""

            if not indent_stack:
                indent_stack.append(depth)
                cls = " class='root'" if depth == 1 else ""
                out.append(f"<ul{cls}><li>")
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

            out.append(f"<a href='{html.escape(url)}' target='_blank' rel='noopener'>{title}</a>{date_html}")

    close_lists(0)
    return "\n".join(out)


def build_page():
    llms_text = fetch_text(LLMS_URL)
    dates = get_lastmod_map()
    tree_html = parse_llms_to_html(llms_text, dates)
    now_str = datetime.now(timezone.utc).strftime("%d/%m/%Y %H:%M UTC")

    page = f"""<!DOCTYPE html>
<html lang="it">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Mappa del sito — AI nella PA</title>
  <style>
    body {{ font-family: system-ui, -apple-system, sans-serif; max-width: 920px; margin: 2rem auto; padding: 0 1.2rem; line-height: 1.65; color: #1f2937; }}
    h1 {{ border-bottom: 2px solid #e5e7eb; padding-bottom: 0.5rem; margin-bottom: 0.25rem; }}
    .meta {{ font-size: 0.85rem; color: #6b7280; margin-bottom: 1.8rem; }}
    .section-title {{ margin-top: 1.8rem; margin-bottom: 0.4rem; color: #111827; font-size: 1.15rem; border-left: 4px solid #2563eb; padding-left: 0.6rem; }}
    ul {{ list-style-type: none; padding-left: 1.4rem; border-left: 1px solid #d1d5db; margin: 0.25rem 0; }}
    ul.root {{ border-left: none; padding-left: 0.2rem; }}
    li {{ margin: 0.35rem 0; }}
    a {{ color: #2563eb; text-decoration: none; font-weight: 500; }}
    a:hover {{ text-decoration: underline; }}
    .date {{ font-size: 0.8rem; color: #6b7280; margin-left: 0.4rem; }}
  </style>
</head>
<body>
  <h1>Albero delle pagine — AI nella PA</h1>
  <div class="meta">Ordine conforme all'indice di GitBook • Ultimo aggiornamento automatico: {now_str}</div>
  {tree_html}
</body>
</html>
"""
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        f.write(page)
    print(f"Generato {OUTPUT_FILE} con successo.")


if __name__ == "__main__":
    build_page()
