#!/usr/bin/env python3
"""统一测试入口：把各包根目录放进 sys.path 后 discover 全部 test_*.py。

用法：D:/python/python.exe scripts/run_tests.py    （或 make test）
"""
from __future__ import annotations

import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]

# (包根目录, 测试目录)；包根进 sys.path，测试目录作 top_level_dir
TEST_TARGETS: list[tuple[pathlib.Path, pathlib.Path]] = [
    (ROOT / "platform", ROOT / "platform" / "hermes_platform" / "tests"),
    (ROOT / "services" / "warehouse", ROOT / "services" / "warehouse" / "hermes_warehouse" / "tests"),
    (ROOT / "services" / "copilot", ROOT / "services" / "copilot" / "hermes_copilot" / "tests"),
    (ROOT / "services" / "audio_analyzer", ROOT / "services" / "audio_analyzer" / "tests"),
    (ROOT / "services" / "ingest", ROOT / "services" / "ingest" / "tests"),
    (ROOT / "services" / "plugins_kb", ROOT / "services" / "plugins_kb" / "tests"),
    (ROOT / "services" / "portal", ROOT / "services" / "portal" / "portal" / "tests"),
    (ROOT, ROOT / "tests"),
]

if __name__ == "__main__":
    loader = unittest.TestLoader()
    suite = unittest.TestSuite()
    for pkg_root, _ in TEST_TARGETS:
        if str(pkg_root) not in sys.path:
            sys.path.insert(0, str(pkg_root))
    for _pkg_root, tests_dir in TEST_TARGETS:
        if tests_dir.exists():
            suite.addTests(loader.discover(str(tests_dir), pattern="test_*.py", top_level_dir=str(tests_dir)))
        else:
            print(f"[skip] 测试目录不存在: {tests_dir}")
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    sys.exit(0 if result.wasSuccessful() else 1)
