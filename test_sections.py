import unittest
from unittest.mock import patch
import collect

class SectionTests(unittest.TestCase):
    def test_jobs_source_failure_keeps_independent_old_date(self):
        saved={'updated':'2026-10-01','items':[{'url':'saved'}]}
        regular={'updated':'2026-12-01','items':[]}
        with patch('collect.build',return_value=regular), patch('collect.institutions.collect',side_effect=ValueError('unavailable')):
            result=collect.refresh({'items':[],'institutions':saved})
        self.assertEqual(result['institutions'],saved)
        self.assertTrue(result['institutionsPartial'])
        self.assertEqual(result['updated'],'2026-12-01')
    def test_refreshes_both_without_changing_civil_service_shape(self):
        section={'updated':'2026-12-01','items':[{'url':'fresh'}]}
        with patch('collect.build',return_value={'version':1,'items':[]}),patch('collect.institutions.collect',return_value=section):
            result=collect.refresh({})
        self.assertEqual(result['institutions'],section)
        self.assertFalse(result['institutionsPartial'])
        self.assertEqual(result['version'],1)

if __name__=='__main__':
    unittest.main()
