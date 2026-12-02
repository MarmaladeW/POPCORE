"""The app shell is served for page URLs, but a missing page file from an older build is a real 404.

Browsers reject HTML served for a script, so returning the shell for /assets/... breaks the page after a deploy.
A page file that exists may be kept by the browser for a year (its name carries a content hash); the app shell and a
missing file may not. Runs the real app.py in its own process with a throwaway database."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

APP_DIR = Path(__file__).resolve().parents[1]
PROBE = r'''
import json, sys
sys.path.insert(0, sys.argv[1])
import glob, os
from app import app, STATIC_DIR
c = app.test_client()
out = {}
built = sorted(glob.glob(os.path.join(STATIC_DIR, 'assets', '*.js')))
paths = ['/assets/Stock-old-build.js', '/stock?series_id=3', '/api/no-such-route']
if built:
    paths.append('/assets/' + os.path.basename(built[0]))
for path in paths:
    r = c.get(path)
    out[path] = [r.status_code, r.content_type, r.headers.get('Cache-Control', '')]
out['built'] = paths[3] if built else ''
print(json.dumps(out))
'''


class SpaFallbackTests(unittest.TestCase):
    def test_missing_asset_is_404_while_pages_get_the_app_shell(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = {**os.environ, 'POPCORE_DB_PATH': str(Path(tmp) / 'probe.db'), 'DISABLE_SCHEDULER': '1',
                   'AUTH0_DOMAIN': 'probe.invalid', 'APP_ENV': 'development', 'SENTRY_DSN': ''}
            run = subprocess.run([sys.executable, '-c', PROBE, str(APP_DIR)], env=env, cwd=tmp,
                                 capture_output=True, text=True, timeout=120)
            self.assertEqual(run.returncode, 0, run.stderr[-2000:])
            result = json.loads(run.stdout.strip().splitlines()[-1])
        self.assertEqual(result['/assets/Stock-old-build.js'][0], 404)
        self.assertNotIn('text/html', result['/assets/Stock-old-build.js'][1])
        self.assertNotIn('immutable', result['/assets/Stock-old-build.js'][2])
        if (APP_DIR / 'static' / 'index.html').exists():
            self.assertEqual(result['/stock?series_id=3'][0], 200)
            self.assertEqual(result['/stock?series_id=3'][2], 'no-cache')
            self.assertTrue(result['built'])
            self.assertEqual(result[result['built']][0], 200)
            self.assertEqual(result[result['built']][2], 'public, max-age=31536000, immutable')
        self.assertEqual(result['/api/no-such-route'][0], 404)


if __name__ == '__main__':
    unittest.main()
