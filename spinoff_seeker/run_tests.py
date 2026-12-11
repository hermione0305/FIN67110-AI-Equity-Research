"""Run all seeker and price-reader regressions with network connections blocked."""
import sys
from pathlib import Path
import socket
import unittest
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
with patch.object(socket.socket,'connect',side_effect=AssertionError('Offline tests forbid network access')),patch('socket.create_connection',side_effect=AssertionError('Offline tests forbid network access')):
    suite=unittest.defaultTestLoader.discover(str(Path(__file__).parent/'tests'))
    suite.addTests(unittest.defaultTestLoader.loadTestsFromNames(['test_closing_price','test_equity_desk']))
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(not result.wasSuccessful())
