from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from quantdesk.store import Store

class StoreTest(unittest.TestCase):
    def test_restart_rollback_backup(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'db'
            store = Store(path)
            with store.connect(True) as db:
                store.put(db, 'stop', True)
            with self.assertRaises(RuntimeError):
                with store.connect(True) as db:
                    store.put(db, 'stop', False)
                    raise RuntimeError()
            backup = path.with_suffix('.backup')
            store.backup(backup)
            with Store(backup).connect() as db:
                self.assertTrue(store.get(db, 'stop'))
