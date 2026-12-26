"""Build a read-only feed from two official Beijing public notice listings."""
from datetime import date, datetime, timedelta, timezone
import institutions
from html import unescape
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from urllib.parse import urljoin, urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

BEIJING = timezone(timedelta(hours=8))
FEED = Path(__file__).with_name('feed.json')
BASE = "https://www.beijing.gov.cn/gongkai/rsxx/gwyzk/"
BACKUP = "https://rsj.beijing.gov.cn/ywsite/bjpta/xwzx/zytz/index.html"
OFFICIAL_PATHS = {
    "www.beijing.gov.cn": "/gongkai/rsxx/gwyzk/",
    "rsj.beijing.gov.cn": "/ywsite/bjpta/xwzx/zytz/",
    "www.bjdj.gov.cn": "/article/",
}
MAX_BYTES = 2 * 1024 * 1024

def clean(value):
    return re.sub(r"\s+", " ", unescape(value)).strip()


def official_url(value, base=BASE):
    # The official examination site wraps ordinary links in a named JS helper.
    # Parse only this literal form. Never evaluate JavaScript from a web page.
    wrapper = re.fullmatch(r"javascript:checkUrl\(\s*(['\"])([^'\"]+)\1\s*\)\s*;?", value)
    if wrapper:
        value = wrapper.group(2)
    parsed = urlsplit(urljoin(base, value))
    prefix = OFFICIAL_PATHS.get(parsed.netloc)
    if parsed.scheme != "https" or not prefix:
        raise ValueError("Article URL must remain on an allowed official HTTPS host")
    if not parsed.path.startswith(prefix) or ".." in parsed.path:
        raise ValueError("Article URL left an allowed official news section")
    return urlunsplit((parsed.scheme, parsed.netloc, parsed.path, "", ""))


def valid_date(value):
    try:
        result = date.fromisoformat(value)
        return result <= datetime.now(BEIJING).date()
    except ValueError:
        return False


def relevant(title):
    # Selection/promotion and student-only talent plans are different processes.
    return ("公务员" in title or "人民警察" in title) and not any(
        term in title for term in ("遴选", "选调", "优培", "拟录用", "拟选调")
    )


def classify(title):
    for words, tag in (
        (("补充录用", "补录"), "补录"),
        (("调剂",), "调剂"),
        (("资格复审", "资格审查"), "资格复审"),
        (("面试",), "面试"),
        (("分数线", "成绩"), "成绩"),
        (("准考证", "笔试", "考前"), "笔试"),
        (("报名", "缴费"), "报名"),
    ):
        if any(word in title for word in words):
            return tag
    return "招考公告"


class IndexParser(HTMLParser):
    """Read dated list items without relying on a particular CSS class."""

    def __init__(self, base=BASE):
        super().__init__(convert_charrefs=True)
        self.base = base
        self.rows = []
        self.row = None
        self.anchor = False
        self.span = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "li":
            self.row = {"title": "", "url": "", "date": ""}
        elif self.row is not None and tag == "a":
            self.anchor = True
            self.row["url"] = attrs.get("href", "")
        elif self.row is not None and tag in ("span", "b"):
            self.span = True

    def handle_data(self, data):
        if self.row is not None:
            if self.anchor:
                self.row["title"] += data
            elif self.span:
                self.row["date"] += data

    def handle_endtag(self, tag):
        if tag == "a":
            self.anchor = False
        elif tag in ("span", "b"):
            self.span = False
        elif tag == "li" and self.row is not None:
            item = {key: clean(value) for key, value in self.row.items()}
            try:
                item["url"] = official_url(item["url"], self.base)
            except ValueError:
                self.row = None
                return
            if relevant(item["title"]) and valid_date(item["date"]):
                item["tag"] = classify(item["title"])
                self.rows.append(item)
            self.row = None


class OfficialRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return super().redirect_request(req, fp, code, msg, headers, official_url(newurl))


def fetch(url):
    request = Request(official_url(url), headers={
        'User-Agent': 'BeijingNoticeIndex/1.0 (twice-daily public notice index)',
        'Accept': 'text/html'
    })
    with build_opener(OfficialRedirects).open(request, timeout=25) as response:
        official_url(response.geturl())
        body = response.read(MAX_BYTES+1)
        if len(body) > MAX_BYTES:
            raise ValueError('Response too large')
        return body.decode(response.headers.get_content_charset() or 'utf-8')


def normalized(item):
    title = clean(item['title'])
    if not relevant(title) or not valid_date(item['date']) or len(title)>180:
        raise ValueError('Unexpected notice')
    return {'title':title, 'url':official_url(item['url']), 'date':item['date'],
            'tag':classify(title), 'summary':''}


def build(previous, reader=fetch):
    statuses, fresh = [], []
    for url in (BASE,BACKUP):
        try:
            parser = IndexParser(url)
            parser.feed(reader(url))
            records = [normalized(i) for i in parser.rows]
            if not records:
                raise ValueError('No relevant notices')
            fresh.extend(records)
            statuses.append({'url':url, 'count':len(records)})
        except (OSError,ValueError,LookupError) as exc:
            print('Source unavailable:',url,type(exc).__name__)
            statuses.append({'url':url, 'count':0})
    if not fresh:
        raise RuntimeError('Neither source returned usable data. Kept the existing feed.')
    titles, urls, merged = set(), set(), []
    combined = [normalized(x) for x in previous]+fresh
    for item in sorted(combined,key=lambda i: i['date'],reverse=True):
        key = re.sub(r'\s+', '', item['title'])
        if key in titles or item['url'] in urls:
            continue
        titles.add(key)
        urls.add(item['url'])
        merged.append(item)
    now = datetime.now(BEIJING)
    return {'version':1, 'checkedAt':now.isoformat(timespec='seconds'),
            'updated':now.date().isoformat(),'sources':statuses,
            'partial':any(not s['count'] for s in statuses), 'items':merged[:30]}


def refresh(previous):
    result = build(previous.get('items', []))
    old = previous.get('institutions')
    try:
        section = institutions.collect(old)
        if not section.get('items'):
            raise ValueError('No public institution notices')
        result.update(institutions=section, institutionsPartial=False)
    except (OSError, ValueError, RuntimeError, LookupError) as exc:
        if not old:
            raise
        result.update(institutions=old, institutionsPartial=True)
        print('::warning::Institution source unavailable, kept its previous date:', type(exc).__name__)
    return result


if __name__ == '__main__':
    old = json.loads(FEED.read_text(encoding='utf-8')) if FEED.exists() else {}
    result = refresh(old)
    temp = FEED.with_suffix('.new')
    body = json.dumps(result,ensure_ascii=False,indent=2)+'\n'
    if len(body.encode('utf-8'))>95000:
        raise ValueError('Feed exceeds relay limit')
    temp.write_text(body,encoding='utf-8')
    temp.replace(FEED)
    print(result['checkedAt'], 'civil service:', len(result['items']), 'sources:', result['sources'])
    print('public institutions:', len(result['institutions']['items']), 'updated:', result['institutions']['updated'])
