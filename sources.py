"""Deterministic source fetchers for `feed.py watch`. No LLM involved.

Each fetcher yields item dicts: url, title, summary, date (datetime.date or None),
label, image. Items from `links` sources start with only url/date; call
`fill_from_page` to load the rest once you know the item is new.
"""

import html
import json
import re
import time
import urllib.error
import urllib.request
from datetime import date, datetime, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from urllib.parse import urljoin
from xml.etree import ElementTree as ET

ATOM = "{http://www.w3.org/2005/Atom}"
SEED_PAPERS_URL = "https://seed.bytedance.com/en/public_papers"


def fetch(url, timeout=30, retries=(5, 20)):
    """GET a URL as text. Retries, since scheduled runs can start before the network is up."""
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; cc-deepfeed/1.0)"})
    for delay in (*retries, None):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read().decode("utf-8", errors="replace")
        except OSError as e:
            permanent = isinstance(e, urllib.error.HTTPError) and e.code < 500 and e.code != 429
            if permanent or delay is None:
                raise
            time.sleep(delay)


def parse_date(text):
    """Parse an ISO 8601 or RFC 822 date string into a date, or None."""
    text = (text or "").strip()
    try:
        return date(*map(int, text[:10].split("-")))
    except (ValueError, TypeError):
        pass
    try:
        return parsedate_to_datetime(text).date()
    except (ValueError, TypeError, IndexError):
        return None


def clean(text):
    """Strip tags and collapse whitespace."""
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", text or "")).split())


def canonical(url):
    """Normalize arXiv links (http/pdf/versioned) to one abstract URL."""
    m = re.match(r"https?://arxiv\.org/(?:abs|pdf)/(\d{4}\.\d+)", url)
    return f"https://arxiv.org/abs/{m.group(1)}" if m else url


def is_sole_author(authors, pattern):
    """True if there is exactly one author and it fully matches the pattern."""
    return len(authors) == 1 and re.fullmatch(pattern, authors[0].strip(), re.IGNORECASE) is not None


def _item(url, title="", summary="", when=None, label=None, image=None, authors=()):
    return {"url": canonical(url), "title": clean(title), "summary": clean(summary),
            "date": when, "label": label, "image": image, "authors": list(authors)}


def read_feed(src):
    """RSS 2.0 or Atom (including arXiv API queries)."""
    root = ET.fromstring(fetch(src["url"]))
    for it in root.iter("item"):
        yield _item(it.findtext("link") or "", it.findtext("title"), it.findtext("description"),
                    parse_date(it.findtext("pubDate")), it.findtext("category"))
    for it in root.iter(f"{ATOM}entry"):
        link = it.find(f"{ATOM}link[@rel='alternate']")
        if link is None:
            link = it.find(f"{ATOM}link")
        yield _item(link.get("href") if link is not None else it.findtext(f"{ATOM}id"),
                    it.findtext(f"{ATOM}title"), it.findtext(f"{ATOM}summary"),
                    parse_date(it.findtext(f"{ATOM}published") or it.findtext(f"{ATOM}updated")),
                    authors=[a.findtext(f"{ATOM}name") or "" for a in it.iter(f"{ATOM}author")])


def read_links(src):
    """Links matching `match` in a sitemap.xml or an HTML index page.

    Sitemap dates are last-modified, so they are only an upper bound on age.
    """
    text = fetch(src["url"])
    if "<loc>" in text:
        found = [(u.findtext("{*}loc") or "", parse_date(u.findtext("{*}lastmod")))
                 for u in ET.fromstring(text).iter() if u.tag.endswith("}url")]
    else:
        found = [(urljoin(src["url"], html.unescape(h)), None)
                 for h in re.findall(r'<a\b[^>]*?href="([^"]+)"', text)]
    for url, modified in dict(found).items():
        if re.search(src["match"], url):
            yield {**_item(url.strip()), "modified": modified}


def read_seed_papers(src):
    """ByteDance Seed's publications page, which embeds its article list as JSON."""
    marker = '"article_list":'
    for offset in range(0, 60, 20):  # 20 per page; papers are sometimes listed weeks late
        text = fetch(f"{SEED_PAPERS_URL}?offset={offset}")
        if marker not in text:
            raise ValueError("ByteDance Seed page layout changed: no article_list")
        articles, _ = json.JSONDecoder().raw_decode(text, text.index(marker) + len(marker))
        for a in articles:
            meta, en = a["ArticleMeta"], a.get("ArticleSubContentEn") or {}
            links = meta.get("ExternalLinks") or []
            yield _item(links[0]["Link"] if links else f"{SEED_PAPERS_URL}#{meta['ArticleID']}",
                        en.get("Title"), en.get("Abstract"),
                        datetime.fromtimestamp(meta["PublishDate"] / 1000, timezone.utc).date(),
                        authors=meta["Author"].split(","))


READERS = {"feed": read_feed, "links": read_links, "bytedance-seed": read_seed_papers}


def read_source(src):
    """Return all items a source currently lists, after the sole_author filter."""
    items = [i for i in READERS[src["type"]](src) if i["url"]]
    if not items:
        raise ValueError("source returned no items (layout or URL changed?)")
    if src.get("sole_author"):
        items = [i for i in items if is_sole_author(i["authors"], src["sole_author"])]
    for i in items:
        i["label"] = src.get("label") or i["label"]
    return items


class _MetaParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.meta = {}

    def handle_starttag(self, tag, attrs):
        if tag == "meta":
            a = dict(attrs)
            key = a.get("property") or a.get("name")
            if key and a.get("content"):
                self.meta.setdefault(key, a["content"])


def fill_from_page(item):
    """Load title, summary, publish date and image from the page's meta tags."""
    parser = _MetaParser()
    parser.feed(fetch(item["url"]))
    meta = parser.meta
    item["title"] = clean(meta.get("og:title"))
    if not item["title"]:
        raise ValueError("page has no og:title")
    item["summary"] = clean(meta.get("og:description") or meta.get("description"))
    item["date"] = parse_date(meta.get("article:published_time"))
    item["image"] = meta.get("og:image")
