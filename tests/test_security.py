"""Regression checks for the manually demonstrated exploits and legitimate access."""
import importlib.util
import os
from pathlib import Path
import tempfile
import unittest
from werkzeug.security import check_password_hash
import sqlite3
import sys

scratch = tempfile.TemporaryDirectory()
os.environ['APP_DB_PATH'] = str(Path(scratch.name) / 'test.db')
spec = importlib.util.spec_from_file_location('demo', Path(__file__).resolve().parents[1] / 'app/app.py')
demo = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = demo
spec.loader.exec_module(demo)
demo.app.config['TESTING'] = True
demo.init_db()


class SecurityTests(unittest.TestCase):
    def setUp(self):
        self.client = demo.app.test_client()

    def login(self, username='admin', password='admin123'):
        self.client.get('/login')
        with self.client.session_transaction() as state:
            token = state['csrf_token']
        return self.client.post('/login', data=dict(username=username, password=password, csrf_token=token))

    def test_echo_is_data(self):
        response = self.client.get('/echo', query_string={'msg': '<script>alert(8)</script>{{7*7}}'})
        self.assertIn(b'&lt;script&gt;', response.data)
        self.assertIn(b'{{7*7}}', response.data)
        self.assertNotIn(b'<script>', response.data)

    def test_sqli_search(self):
        self.assertIn(b'admin', self.client.get('/search?username=admin').data)
        for name in ["admin' OR '1'='1", "admin' AND '1'='2", "'"]:
            response = self.client.get('/search', query_string={'username': name})
            self.assertEqual(response.status_code, 200)
            self.assertNotIn(b'<li>', response.data)
            self.assertNotIn(b'SELECT', response.data)

    def test_login_sqli_with_valid_csrf(self):
        self.assertEqual(self.login("admin' -- ", 'wrong').status_code, 401)
        self.assertEqual(self.client.get('/admin').status_code, 403)

    def test_authentication_and_roles(self):
        self.assertEqual(self.login('user', 'wrong').status_code, 401)
        self.assertEqual(self.login('user', 'user123').status_code, 302)
        self.assertEqual(self.client.get('/admin').status_code, 403)
        self.assertEqual(self.login().status_code, 302)
        self.assertEqual(self.client.get('/admin').status_code, 200)

    def test_forged_cookies(self):
        self.client.set_cookie('role', 'admin')
        self.client.set_cookie('user', 'admin')
        self.client.set_cookie('session', 'forged')
        self.assertEqual(self.client.get('/admin').status_code, 403)
        self.assertIn(b'guest', self.client.get('/profile').data)

    def test_file_disclosure(self):
        for path in ['/files/', '/files/secret.txt', '/files/../app.py', '/files/%2e%2e/app.py']:
            self.assertEqual(self.client.get(path).status_code, 403)

    def test_csrf_and_cookie_flags(self):
        self.assertEqual(self.client.post('/login', data={'username':'admin', 'password':'admin123'}).status_code, 400)
        response = self.client.get('/login')
        cookie = response.headers['Set-Cookie']
        self.assertIn('HttpOnly', cookie)
        self.assertIn('SameSite=Lax', cookie)
        self.assertEqual(self.client.post('/login', data={'csrf_token': 'wrong'}).status_code, 400)

    def test_headers_on_errors(self):
        for path in ['/', '/echo', '/admin', '/missing']:
            headers = self.client.get(path).headers
            self.assertEqual(headers['X-Frame-Options'], 'DENY')
            self.assertEqual(headers['X-Content-Type-Options'], 'nosniff')
            self.assertIn("script-src 'none'", headers['Content-Security-Policy'])

    def test_calculator_rejects_code(self):
        self.assertEqual(self.client.get('/calculate?op=add&a=2&b=3').json, {'result': 5})
        for query in ('expr=__import__("os").getcwd()', 'op=eval&a=1&b=2', 'a=1000001', 'a=bad'):
            self.assertEqual(self.client.get('/calculate?' + query).status_code, 400)

    def test_password_hashes(self):
        with sqlite3.connect(demo.DB_PATH) as conn:
            stored = conn.execute("SELECT password FROM users WHERE username = 'admin'").fetchone()[0]
        self.assertNotEqual(stored, 'admin123')
        self.assertTrue(check_password_hash(stored, 'admin123'))


if __name__ == '__main__':
    unittest.main(verbosity=2)
