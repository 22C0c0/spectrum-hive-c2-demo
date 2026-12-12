import json
import threading
import time
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
import sys
sys.path.insert(0, str(ROOT))

from server import SpectrumHiveHandler  # noqa: E402
from backend.perf import PerfTracker  # noqa: E402
from backend.simulator import SpectrumHiveSimulator  # noqa: E402
from backend.storage import ReportStore  # noqa: E402


def post_json(url, payload):
    req = urllib.request.Request(url, data=json.dumps(payload).encode('utf-8'), headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=5) as resp:
        return resp.status, json.loads(resp.read().decode('utf-8'))


def get_json(url):
    with urllib.request.urlopen(url, timeout=5) as resp:
        return resp.status, json.loads(resp.read().decode('utf-8'))


class BackendApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        scenario = json.loads((ROOT / 'data' / 'scenario_default.json').read_text())
        SpectrumHiveHandler.simulator = SpectrumHiveSimulator(scenario)
        SpectrumHiveHandler.store = ReportStore(ROOT / 'reports')
        SpectrumHiveHandler.perf = PerfTracker()
        SpectrumHiveHandler.store.ensure()
        SpectrumHiveHandler.root_dir = ROOT
        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), SpectrumHiveHandler)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        time.sleep(0.05)
        cls.base = f'http://127.0.0.1:{cls.port}'

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)

    def test_health_and_state(self):
        status, data = get_json(self.base + '/api/health')
        self.assertEqual(status, 200)
        self.assertTrue(data['ok'])
        status, data = get_json(self.base + '/api/state')
        self.assertEqual(status, 200)
        self.assertIn('signals', data['state'])
        self.assertIn('targets', data['state'])

    def test_simulation_and_action(self):
        status, data = post_json(self.base + '/api/reset', {})
        self.assertEqual(status, 200)
        status, data = post_json(self.base + '/api/simulate', {})
        self.assertEqual(status, 200)
        state = data['state']
        self.assertEqual(state['alertLevel'], 'HIGH')
        self.assertTrue(any(t['id'] == 'T-04' for t in state['targets']))
        status, data = post_json(self.base + '/api/action', {'action': 'track', 'targetId': 'T-04'})
        self.assertEqual(status, 200)
        self.assertTrue(data['ok'])

    def test_export(self):
        status, data = post_json(self.base + '/api/export', {'name': 'test'})
        self.assertEqual(status, 200)
        self.assertTrue(Path(data['path']).exists())


if __name__ == '__main__':
    unittest.main()
