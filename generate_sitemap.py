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


def get_sitemap_data():
    """Restituisce (dates_dict, valid_urls_set) da sitemap-pages.xml."""
    dates = {}
    valid_urls = set()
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
                valid_urls.add(clean)
                dates[clean] = (
                    lastmod.text.strip()[:10]
                    if (lastmod is not None and lastmod.text)
                    else ""
                )
    except Exception as e:
        print(f"Avviso sitemap-pages.xml: {e}")
    return dates, valid_urls


def normalize_href(href):
    href = (href or "").strip()
    if not href or href == "#":
        return ""
    if href.startswith("/"):
        full = "https://transizionedigitale.gitbook.io" + href
    elif href.startswith("http"):
        full = href
    else:
        full = urljoin(BASE_URL + "/", href)
    parsed = urlparse(full)
    clean = f"{parsed.scheme}://{parsed.netloc}{parsed.path}".rstrip("/")
    return re.sub(r"\.md$", "", clean)


def is_clickable_page(url, valid_urls):
    """Restituisce True solo se l'URL corrisponde a una pagina reale presente nella sitemap."""
    if not url:
        return False
    if url.endswith("/llms.txt"):
        return False
    if valid_urls:
        return url in valid_urls
    return True


def make_non_clickable_node(title_escaped):
    return (
        f"<span class='node-label'>"
        f"<span class='node-icon' aria-hidden='true'>📁</span>"
        f"{title_escaped}</span>"
    )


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


def render_ul_from_dom(ul_tag, dates, valid_urls, is_root=False):
    items_html = []
    for li in ul_tag.find_all("li", recursive=False):
        direct_link = None
        for a in li.find_all("a", href=True):
            if a.find_parent("li") == li:
                direct_link = a
                break

        sub_uls = [u for u in li.find_all("ul") if u.find_parent("li") == li]
        parts = []
        li_date = ""

        if direct_link:
            title = " ".join(direct_link.get_text(" ", strip=True).split())
            url = normalize_href(direct_link["href"])
            if "gitbook.com" in url and "gitbook.io" not in url:
                continue

            if is_clickable_page(url, valid_urls):
                lastmod = dates.get(url, "")
                li_date = lastmod
                badge = f" <span class='date'>({lastmod})</span>" if lastmod else ""
                parts.append(
                    f"<a href='{html.escape(url)}' target='_blank' rel='noopener'>{html.escape(title)}</a>{badge}"
                )
            else:
                parts.append(make_non_clickable_node(html.escape(title)))
        else:
            clone = BeautifulSoup(str(li), "html.parser")
            for u in clone.find_all("ul"):
                u.decompose()
            group_title = " ".join(clone.get_text(" ", strip=True).split())
            if group_title:
                parts.append(make_non_clickable_node(html.escape(group_title)))

        for sub_ul in sub_uls:
            sub_rendered = render_ul_from_dom(sub_ul, dates, valid_urls, is_root=False)
            if sub_rendered:
                parts.append(sub_rendered)

        if parts:
            data_date = f" data-date='{html.escape(li_date)}'" if li_date else " data-date=''"
            items_html.append(f"<li{data_date}>{''.join(parts)}</li>")

    if not items_html:
        return ""
    cls = " class='root'" if is_root else ""
    return f"<ul{cls}>\n" + "\n".join(items_html) + "\n</ul>"


def extract_from_sidebar(dates, valid_urls):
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
            rendered = render_ul_from_dom(ul, dates, valid_urls, is_root=True)
            if rendered:
                blocks.append(rendered)
        return "\n".join(blocks)
    except Exception as e:
        print(f"Avviso sidebar HTML: {e}")
        return ""


def extract_from_llms(dates, valid_urls):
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

            if is_clickable_page(url, valid_urls):
                lastmod = dates.get(url, "")
                badge = f" <span class='date'>({lastmod})</span>" if lastmod else ""
                data_date = f" data-date='{html.escape(lastmod)}'" if lastmod else " data-date=''"
                node_html = f"<a href='{html.escape(url)}' target='_blank' rel='noopener'>{title}</a>{badge}"
            else:
                data_date = " data-date=''"
                node_html = make_non_clickable_node(title)

            if not indent_stack:
                indent_stack.append(depth)
                out.append("<ul class='root'><li" + data_date + ">")
            elif depth > indent_stack[-1]:
                indent_stack.append(depth)
                out.append("<ul><li" + data_date + ">")
            elif depth == indent_stack[-1]:
                out.append("</li><li" + data_date + ">")
            else:
                while len(indent_stack) > 1 and indent_stack[-1] > depth:
                    indent_stack.pop()
                    out.append("</li></ul>")
                out.append("</li><li" + data_date + ">")
            out.append(node_html)

    close_lists(0)
    return "\n".join(out)


def build_page():
    dates, valid_urls = get_sitemap_data()
    source_label = "menu di navigazione di GitBook"
    tree_html = extract_from_sidebar(dates, valid_urls)

    if not tree_html.strip():
        print("Menu HTML non disponibile staticamente, uso llms.txt come fallback...")
        source_label = "indice GitBook (llms.txt)"
        tree_html = extract_from_llms(dates, valid_urls)

    now_str = datetime.now(timezone.utc).strftime("%d/%m/%Y %H:%M UTC")

    page = f"""<!DOCTYPE html>
<html lang="it">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Mappa del sito — AI nella PA</title>
  <style>
    body {{ font-family: system-ui, -apple-system, sans-serif; max-width: 960px; margin: 0 auto 2.5rem; padding: 0 1.2rem; line-height: 1.65; color: #1f2937; background: #ffffff; }}
    .sticky-header {{ position: sticky; top: 0; z-index: 20; background: #ffffff; padding: 1.2rem 0 0.85rem; border-bottom: 1px solid #e5e7eb; box-shadow: 0 4px 12px rgba(15, 23, 42, 0.05); }}
    h1 {{ border-bottom: 2px solid #e5e7eb; padding-bottom: 0.45rem; margin: 0 0 0.25rem; font-size: 1.75rem; }}
    .meta {{ font-size: 0.85rem; color: #6b7280; margin-bottom: 0.85rem; }}
    .toolbar {{ display: flex; flex-wrap: wrap; gap: 0.75rem; align-items: center; background: #f9fafb; border: 1px solid #e5e7eb; padding: 0.75rem 0.95rem; border-radius: 8px; margin-bottom: 0; }}
    .toolbar input[type="search"], .toolbar input[type="date"] {{ padding: 0.45rem 0.65rem; border: 1px solid #cbd5e1; border-radius: 6px; font-size: 0.9rem; background: #fff; color: #111827; }}
    .toolbar input[type="search"] {{ flex: 1 1 240px; min-width: 0; }}
    .toolbar label {{ font-size: 0.85rem; color: #374151; display: flex; align-items: center; gap: 0.35rem; }}
    .toolbar button {{ padding: 0.45rem 0.8rem; border: 1px solid #cbd5e1; border-radius: 6px; background: #fff; color: #374151; font-size: 0.85rem; cursor: pointer; font-weight: 500; }}
    .toolbar button:hover {{ background: #f3f4f6; }}
    .count {{ font-size: 0.85rem; color: #4b5563; margin-left: auto; }}
    .section-title {{ margin-top: 1.6rem; margin-bottom: 0.4rem; color: #111827; font-size: 1.05rem; font-weight: 700; text-transform: uppercase; letter-spacing: 0.03em; border-left: 4px solid #2563eb; padding-left: 0.6rem; }}
    .node-label {{ font-weight: 600; color: #4b5563; font-style: italic; display: inline-flex; align-items: center; gap: 0.35rem; }}
    .node-icon {{ font-style: normal; opacity: 0.85; }}
    ul {{ list-style-type: none; padding-left: 1.4rem; border-left: 1px solid #d1d5db; margin: 0.25rem 0; }}
    ul.root {{ border-left: none; padding-left: 0.2rem; }}
    li {{ margin: 0.35rem 0; }}
    a {{ color: #2563eb; text-decoration: none; font-weight: 500; }}
    a:hover {{ text-decoration: underline; }}
    .date {{ font-size: 0.8rem; color: #6b7280; margin-left: 0.4rem; font-weight: normal; }}
    .hidden {{ display: none !important; }}
    #empty-msg {{ display: none; padding: 1rem; background: #fef3c7; border: 1px solid #f59e0b; border-radius: 6px; color: #92400e; margin-top: 1rem; }}
    @media (max-width: 640px) {{
      body {{ padding: 0 0.85rem; }}
      .sticky-header {{ padding: 0.6rem 0 0.55rem; }}
      h1 {{ font-size: 1.2rem; padding-bottom: 0.3rem; border-bottom-width: 1px; }}
      .meta {{ display: none; }}
      .toolbar {{ gap: 0.45rem; padding: 0.55rem 0.65rem; }}
      .toolbar input[type="search"], .toolbar input[type="date"] {{ padding: 0.38rem 0.5rem; font-size: 0.85rem; }}
      .toolbar input[type="search"] {{ flex: 1 1 100%; }}
      .toolbar label, .toolbar button, .count {{ font-size: 0.8rem; }}
      .count {{ margin-left: 0; width: 100%; }}
      ul {{ padding-left: 1rem; }}
    }}
  </style>
</head>
<body>
  <div class="sticky-header">
    <h1>Albero delle pagine — AI nella PA</h1>
    <div class="meta">Struttura estratta da {source_label} • Ultimo aggiornamento: {now_str}</div>

    <div class="toolbar" role="search">
      <input id="q" type="search" placeholder="Cerca per titolo o parola chiave..." aria-label="Cerca pagina">
      <label>
        Aggiornate dal:
        <input id="from-date" type="date" aria-label="Aggiornate dal">
      </label>
      <button id="reset-btn" type="button">Azzera filtri</button>
      <span id="result-count" class="count"></span>
    </div>
  </div>

  <div id="tree-container">
    {tree_html}
  </div>
  <div id="empty-msg">Nessuna pagina corrisponde ai filtri selezionati.</div>

  <script>
    (function () {{
      const qInput = document.getElementById('q');
      const dateInput = document.getElementById('from-date');
      const resetBtn = document.getElementById('reset-btn');
      const container = document.getElementById('tree-container');
      const countEl = document.getElementById('result-count');
      const emptyMsg = document.getElementById('empty-msg');

      const allLis = Array.from(container.querySelectorAll('li'));
      const totalLinks = container.querySelectorAll('li a').length;

      function applyFilters() {{
        const term = qInput.value.trim().toLowerCase();
        const minDate = dateInput.value;

        allLis.forEach(li => li.classList.remove('hidden'));

        const matchedLis = new Set();
        allLis.forEach(li => {{
          const targetEl = li.querySelector(':scope > a, :scope > .node-label');
          const text = (targetEl ? targetEl.textContent : li.textContent || '').toLowerCase();
          const liDate = li.getAttribute('data-date') || '';

          const matchesText = !term || text.includes(term);
          const matchesDate = !minDate || (liDate && liDate >= minDate);

          if (matchesText && matchesDate) {{
            matchedLis.add(li);
          }}
        }});

        const keepLis = new Set(matchedLis);
        matchedLis.forEach(li => {{
          let parent = li.parentElement ? li.parentElement.closest('li') : null;
          while (parent) {{
            keepLis.add(parent);
            parent = parent.parentElement ? parent.parentElement.closest('li') : null;
          }}
        }});

        allLis.forEach(li => {{
          if (!keepLis.has(li)) {{
            li.classList.add('hidden');
          }}
        }});

        const headings = Array.from(container.querySelectorAll('h2.section-title'));
        headings.forEach(h2 => {{
          let hasVisible = false;
          let sib = h2.nextElementSibling;
          while (sib && !sib.matches('h2.section-title')) {{
            if (sib.matches('ul')) {{
              const visibleItems = Array.from(sib.querySelectorAll('li')).filter(
                item => !item.classList.contains('hidden') && item.querySelector(':scope > a, :scope > .node-label')
              );
              if (visibleItems.length > 0) {{
                hasVisible = true;
                break;
              }}
            }}
            sib = sib.nextElementSibling;
          }}
          h2.classList.toggle('hidden', !hasVisible);
        }});

        const visibleLinks = Array.from(container.querySelectorAll('li:not(.hidden) > a')).length;
        const isFiltered = Boolean(term || minDate);
        countEl.textContent = isFiltered
          ? `Trovate ${{visibleLinks}} su ${{totalLinks}} pagine`
          : `${{totalLinks}} pagine totali`;
        emptyMsg.style.display = visibleLinks === 0 ? 'block' : 'none';
      }}

      qInput.addEventListener('input', applyFilters);
      dateInput.addEventListener('change', applyFilters);
      resetBtn.addEventListener('click', () => {{
        qInput.value = '';
        dateInput.value = '';
        applyFilters();
        qInput.focus();
      }});

      applyFilters();
    }})();
  </script>
</body>
</html>
"""
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        f.write(page)
    print(f"Generato {OUTPUT_FILE} con successo.")


if __name__ == "__main__":
    build_page()
