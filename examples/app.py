"""Streamlit 本地界面。仓库根目录需可导入 examples 下的原始算例。"""

import sys
from pathlib import Path

root = str(Path(__file__).resolve().parents[1])
if root not in sys.path:
    sys.path.insert(0, root)

from optoeda.ui.views import run


run()
