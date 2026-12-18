"""运行 python -m optoeda，检查 Python 和核心依赖能否导入。"""

import platform
from importlib.metadata import version

import numpy
import pydantic
import scipy


def main() -> None:
    print(f"OptoEDA {version('optoeda')} | Python {platform.python_version()}")
    for module in (numpy, scipy, pydantic):
        print(f"{module.__name__} {module.__version__}")


if __name__ == "__main__":
    main()
