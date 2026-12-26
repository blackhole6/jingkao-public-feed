from unittest import TestCase
from collect import BASE, BACKUP, build

ROW = '<li><a href="./202501/t20250108_12345.html">北京市各级机关公务员考试公告</a><span>2025-01-08</span></li>'

class FeedTests(TestCase):
    def test_safety_and_deduplication(self):
        page=ROW + ROW.replace('公务员','定向选调公务员') + ROW.replace('./','https://invalid.example/')
        feed=build([],lambda url: page)
        self.assertEqual(len(feed['items']),1)
        self.assertTrue(feed['items'][0]['url'].startswith(BASE))
        self.assertFalse(feed['partial'])

    def test_keep_previous(self):
        previous=build([],lambda url: ROW)['items']
        data=build(previous,lambda url: '' if url==BASE else ROW.replace('考试公告','补录公告'))
        self.assertTrue(data['partial'])
        self.assertEqual(len(data['items']),2)
        self.assertTrue(any(r['url'].startswith(BACKUP.rsplit('/', 1)[0]+'/') for r in data['items']))

    def test_no_overwrite_when_blocked(self):
        with self.assertRaises(RuntimeError):
            build([],lambda url:'<p>unavailable</p>')
