from django.test import TestCase
from .views import _script_json


class DashboardJsonSecurityTests(TestCase):
    def test_script_json_escapes_html_delimiters(self):
        payload = _script_json({'label': '</script><script>alert(1)</script>&'})
        self.assertNotIn('</script>', payload)
        self.assertIn(r'\u003C/script\u003E', payload)
        self.assertIn(r'\u0026', payload)
