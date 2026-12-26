"""Collect public Beijing institution recruitment notices, without applicant data."""
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
import json
import re
import time
from urllib.parse import urljoin, urlsplit, urlunsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler

BASE = 'https://rsj.beijing.gov.cn/xxgk/gkzp/'
LIMIT = 24


def safe_url(value, base=BASE):
    p = urlsplit(urljoin(base, value))
    if p.scheme != 'https' or p.netloc != 'rsj.beijing.gov.cn' or not p.path.startswith('/xxgk/gkzp/') or '..' in p.path or '%' in p.path:
        raise ValueError('URL left the official recruitment section')
    return urlunsplit((p.scheme, p.netloc, p.path, '', ''))


class SafeRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        safe_url(newurl, req.full_url)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url):
    url = safe_url(url)
    with build_opener(SafeRedirect()).open(Request(url, headers={'User-Agent': 'JingkaoPublicRecruitment/1.0', 'Accept': 'text/html'}), timeout=20) as response:
        safe_url(response.geturl())
        raw = response.read(2 * 1024 * 1024 + 1)
        if len(raw) > 2 * 1024 * 1024:
            raise ValueError('Response exceeded 2 MiB')
        text = raw.decode(response.headers.get_content_charset() or 'utf-8')
        if any(marker in text.lower() for marker in ('captcha', '验证码', '访问验证', '安全验证', '人机验证')):
            raise ValueError('Official source requested access verification')
        return text


def relevant(title):
    return ('公开招聘' in title or '人才引进公告' in title) and not any(word in title for word in ('公示', '成绩', '结果', '名单', '资格审查', '面试通知', '笔试通知', '考试安排', '延期', '取消', '补充公告'))


class Parser(HTMLParser):
    def __init__(self, base=BASE):
        super().__init__(convert_charrefs=True)
        self.base, self.rows, self.row = base, [], None
        self.anchor, self.span = False, False
        self.anchor_title = False
        self.depth, self.parts, self.links = 0, [], []
        self.paragraph = ''

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'li':
            self.row = {'title': '', 'date': '', 'url': ''}
        if self.row is not None and tag == 'a':
            self.anchor = True
            self.row['url'] = attrs.get('href', '')
            self.row['title'] = attrs.get('title', '')
            self.anchor_title = bool(self.row['title'])
        if self.row is not None and tag == 'span':
            self.span = True
        if tag == 'div':
            if self.depth:
                self.depth += 1
            elif 'TRS_UEDITOR' in attrs.get('class', ''):
                self.depth = 1
        if self.depth and tag in ('p', 'br', 'tr') and self.paragraph.strip():
            self.parts.append(self.paragraph.strip())
            self.paragraph = ''
        if tag == 'a':
            try:
                link = safe_url(attrs.get('href', ''), self.base)
                if re.search(r'\.(?:xlsx?|docx?|pdf|zip)$', urlsplit(link).path, re.I):
                    self.links.append(link)
            except ValueError:
                pass

    def handle_data(self, text):
        if self.row is not None:
            if self.anchor and not self.anchor_title:
                self.row['title'] += text
            elif self.span:
                self.row['date'] += text
        if self.depth:
            self.paragraph += text

    def handle_endtag(self, tag):
        if tag == 'a':
            self.anchor = False
        if tag == 'span':
            self.span = False
        if tag == 'li' and self.row is not None:
            item = {k: re.sub(r'\s+', ' ', v).strip() for k, v in self.row.items()}
            self.row = None
            try:
                item['url'] = safe_url(item['url'], self.base)
                day = date.fromisoformat(item['date'])
                if relevant(item['title']) and day <= datetime.now(timezone(timedelta(hours=8))).date():
                    self.rows.append(item)
            except ValueError:
                pass
        if self.depth and tag == 'p' and self.paragraph.strip():
            self.parts.append(self.paragraph.strip())
            self.paragraph = ''
        if tag == 'div' and self.depth:
            self.depth -= 1
            if not self.depth and self.paragraph.strip():
                self.parts.append(self.paragraph.strip())
                self.paragraph = ''


DATE = re.compile(r'(?:(?P<y>20\d{2})年)?(?:(?P<m>\d{1,2})月)?(?P<d>\d{1,2})日(?:\s*(?:上午|下午)?\s*(?P<h>\d{1,2})(?:[:：](?P<mi>\d{2})|时(?P<cm>\d{1,2})?分?))?')


def format_date(match, year=None, month=None):
    year = int(match['y']) if match['y'] else year
    month = int(match['m']) if match['m'] else month
    if year is None or month is None:
        return ''
    try:
        day = date(year, month, int(match['d'])).isoformat()
        if match['h']:
            hour = int(match['h'])
            minute = int(match['mi'] or match['cm'] or 0)
            if '下午' in match.group() and hour < 12:
                hour += 12
            datetime(year, month, int(match['d']), hour, minute)
            return day + ' {:02d}:{:02d}'.format(hour, minute)
        return day
    except ValueError:
        return ''


def registration_dates(parts):
    candidates = []
    for i, part in enumerate(parts):
        if re.search(r'报名(?:时间|期限|日期)|报名.{0,6}截止|报名工作|报名方式', part):
            # A short heading may put the actual dates in the following paragraph.
            text = part + (' ' + parts[i+1] if len(part) < 25 and i+1 < len(parts) else '')
            if any(term in text for term in ('笔试时间', '面试时间')):
                text = re.split(r'笔试时间|面试时间', text)[0]
            dates = list(DATE.finditer(text))
            if not dates:
                continue
            first = dates[0]
            begin = format_date(first)
            if len(dates) >= 2 and re.search(r'至|到|—|~|～|－|\-', text[first.end():dates[1].start()]):
                second = dates[1]
                end = format_date(second, int(first['y']) if first['y'] else None, int(first['m']) if first['m'] else None)
                if begin and end and end[:10] >= begin[:10]:
                    candidates.append((begin, end))
            elif re.search(r'截止|截至|即日起至|即日起到', text[:first.start()]):
                candidates.append(('', begin))
            elif re.match(r'前', text[first.end():]) and re.search(r'发送|提交|投递|报名', text[first.end():]):
                candidates.append(('', begin))
            elif re.search(r'起|开始', text[first.end():first.end()+8]):
                candidates.append((begin, ''))
    distinct = set(candidates)
    return next(iter(distinct)) if len(distinct) == 1 else ('', '')


def staffing(parts):
    text = '\n'.join(parts).replace('事业单位编制', '事业编制')
    negative = r'(?:不|未).{0,5}(?:纳入|列入|使用|解决|具有|提供|享受|办理|占用|属于).{0,6}事业编制|非事业编制|无事业编制'
    positive = re.sub(negative, '', text)
    inside = bool(re.search(r'(?:纳入|列入|使用|解决|具有|提供|享受|办理|占用|为|招聘).{0,10}事业编制|事业编制(?:岗位|待遇|管理)', positive))
    outside = bool(re.search(negative + r'|编外|劳务派遣', text))
    # A description of the employer as a public institution is insufficient.
    if inside and (outside or re.search(r'部分.{0,12}(?:岗位|人员|事业编制)', text)):
        return '编制待核'
    if outside:
        return '编外'
    if inside:
        return '明确事业编'
    return '编制待核'


def collect(previous=None, fetcher=fetch):
    previous = previous if isinstance(previous, dict) else {}
    cached = {item.get('url'): item for item in previous.get('items', []) if isinstance(item, dict)}
    rows = {}
    for page in range(2):
        url = BASE if page == 0 else BASE + 'index_1.html'
        parser = Parser(url)
        parser.feed(fetcher(url))
        if not parser.rows:
            raise ValueError('No public recruitment notices in official list')
        for row in parser.rows:
            rows.setdefault(row['url'], row)
    items = []
    cutoff = (datetime.now(timezone(timedelta(hours=8))).date() - timedelta(days=7)).isoformat()
    for row in sorted(rows.values(), key=lambda item: (item['date'], item['title']), reverse=True)[:LIMIT]:
        old = cached.get(row['url'])
        if (old and old.get('date') == row['date'] and old.get('title') == row['title'] and row['date'] < cutoff
                and set(old) == {'title', 'url', 'date', 'start', 'end', 'staffing', 'attachment', 'summary'}
                and all(isinstance(v, str) for v in old.values()) and old['staffing'] in ('明确事业编', '编外', '编制待核')):
            items.append(old)
            continue
        parser = Parser(row['url'])
        parser.feed(fetcher(row['url']))
        if not parser.parts:
            raise ValueError('Official article body missing: ' + row['url'])
        start, end = registration_dates(parser.parts)
        kind = staffing(parser.parts)
        summary = '公开招聘公告。' + kind + '。' + ('报名截止' + end + '（北京时间）。' if end else '报名日期请核对官方公告及岗位附件。')
        items.append(dict(row, start=start, end=end, staffing=kind,
                          attachment=parser.links[0] if parser.links else '', summary=summary))
        time.sleep(0.15)
    return {'updated': datetime.now(timezone(timedelta(hours=8))).date().isoformat(), 'items': items}


if __name__ == '__main__':
    print(json.dumps(collect(), ensure_ascii=False, indent=2))
