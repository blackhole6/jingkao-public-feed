import json
from pathlib import Path
import unittest
from unittest.mock import patch
import institutions as i


class InstitutionsTests(unittest.TestCase):
    def test_date_range_exact_time_and_omitted_year(self):
        self.assertEqual(i.registration_dates(['报名时间：2026年12月25日9:00至12月30日17时30分。']), ('2026-12-25 09:00','2026-12-30 17:30'))

    def test_end_only_and_date_only(self):
        self.assertEqual(i.registration_dates(['报名时间：报名截止到2027年1月8日。']), ('','2027-01-08'))
        self.assertEqual(i.registration_dates(['报名时间：即日起至2027年1月8日。']), ('','2027-01-08'))
        self.assertEqual(i.registration_dates(['报名时间：2026年12月25日至2027年1月8日。']), ('2026-12-25','2027-01-08'))

    def test_heading_followed_by_range(self):
        self.assertEqual(i.registration_dates(['（一）报名时间','2026年12月25日9时至2027年1月8日17时。']), ('2026-12-25 09:00','2027-01-08 17:00'))
        self.assertEqual(i.registration_dates(['四、报名方式','应聘人员请于2027年1月8日前将报名表发送至指定邮箱。']), ('','2027-01-08'))
        self.assertEqual(i.registration_dates(['报名时间：即日起至2026年12月23日17:00']), ('','2026-12-23 17:00'))

    def test_full_title_attribute_overrides_truncated_display(self):
        parser=i.Parser()
        parser.feed('<li><a href="./202612/a.html" title="事业单位公开招聘公告（完整标题）">事业单位公开招聘...</a><span>2026-12-25</span></li>')
        self.assertEqual(parser.rows[0]['title'],'事业单位公开招聘公告（完整标题）')

    def test_ambiguity_unknown_year_and_bad_dates_remain_empty(self):
        for parts in [['报名时间：12月25日至12月31日'], ['报名时间：2026年2月30日至2026年3月1日'], ['报名时间：2026年12月25日至2026年12月31日','报名时间：2027年1月1日至2027年1月5日'], ['面试时间：2027年1月5日']]:
            self.assertEqual(i.registration_dates(parts), ('',''))

    def test_afternoon_time(self):
        self.assertEqual(i.registration_dates(['报名截止时间2027年1月8日下午5时30分']), ('','2027-01-08 17:30'))

    def test_staffing_conservative(self):
        cases = {'我单位为事业单位，现公开招聘': '编制待核', '聘用后纳入事业编制管理': '明确事业编', '本次岗位为编外人员': '编外', '不纳入事业编制': '编外', '采用劳务派遣，其他岗位纳入事业编制': '编制待核', '招聘事业编制工作人员': '明确事业编'}
        for text, expected in cases.items():
            self.assertEqual(i.staffing([text]), expected, text)
        self.assertEqual(i.staffing(['不占用事业编制']), '编外')
        self.assertEqual(i.staffing(['部分纳入事业编制，其他岗位另定']), '编制待核')
        self.assertEqual(i.staffing(['按照事业编制人员招聘管理办法开展工作']), '编制待核')

    def test_external_urls_and_redirects_rejected(self):
        for url in ['http://rsj.beijing.gov.cn/xxgk/gkzp/a', 'https://evil.example/a', 'https://rsj.beijing.gov.cn.evil.example/xxgk/gkzp/a', 'https://rsj.beijing.gov.cn/xxgk/gkzp/../a', 'https://rsj.beijing.gov.cn/xxgk/gkzp/%2e%2e/a']:
            with self.assertRaises(ValueError):
                i.safe_url(url)
        class Req:
            full_url=i.BASE
        with self.assertRaises(ValueError):
            i.SafeRedirect().redirect_request(Req(),None,302,'redirect',{},'https://evil.example/a')

    def test_filters_non_recruitment(self):
        for title in ['公开招聘拟聘用人员公示','公开招聘笔试成绩','公开招聘面试通知','招聘成绩名单','公开招聘补充公告']:
            self.assertFalse(i.relevant(title))
        self.assertTrue(i.relevant('北京市事业单位公开招聘公告'))

    def test_body_dates_and_attachment(self):
        p=i.Parser(i.BASE+'202612/a.html')
        p.feed('<div class="TRS_UEDITOR"><p>报名截止2027年1月8日。</p><p>纳入事业编制管理。</p></div><a href="./jobs.xlsx">岗位附件</a>')
        self.assertEqual(p.parts,['报名截止2027年1月8日。','纳入事业编制管理。'])
        self.assertEqual(p.links,[i.BASE+'202612/jobs.xlsx'])

    def test_collect_failure_raises(self):
        with self.assertRaises(OSError):
            i.collect(fetcher=lambda url: (_ for _ in ()).throw(OSError('offline')))
        with self.assertRaises(ValueError):
            i.collect(fetcher=lambda url: '<html>maintenance</html>')

    def test_item_limit_and_reuse_need_only_two_list_requests(self):
        previous=[]
        for n in range(30):
            previous.append({'title':str(n)+'事业单位公开招聘公告','url':i.BASE+'202601/a'+str(n)+'.html','date':'2026-01-05','start':'','end':'','staffing':'编制待核','attachment':'','summary':'公开招聘。'})
        listing=''.join('<li><a href="'+r['url']+'">'+r['title']+'</a><span>'+r['date']+'</span></li>' for r in previous)
        calls=[]
        def fetch(url):
            calls.append(url)
            return listing
        output=i.collect({'items':previous},fetcher=fetch)
        self.assertEqual(len(output['items']),24)
        self.assertEqual(len(calls),2)

    def test_collect_schema_and_reuses_old_articles(self):
        title='事业单位公开招聘公告'
        listing='<li><a href="./202601/a.html">'+title+'</a><span>2026-01-05</span></li>'
        calls=[]
        def fetch(url):
            calls.append(url)
            if url in (i.BASE,i.BASE+'index_1.html'): return listing
            return '<div class="TRS_UEDITOR"><p>报名截止时间2026年1月20日。</p><p>纳入事业编制管理。</p></div><a href="./jobs.xlsx">附件</a>'
        with patch.object(i.time,'sleep'):
            first=i.collect(fetcher=fetch)
            second=i.collect(first,fetcher=fetch)
        self.assertEqual(len(first['items']),1)
        self.assertEqual(first['items'],second['items'])
        self.assertEqual(len(calls),5)
        self.assertEqual(set(first['items'][0]),{'title','url','date','start','end','staffing','attachment','summary'})
        self.assertEqual(first['items'][0]['staffing'],'明确事业编')

if __name__=='__main__': unittest.main()
