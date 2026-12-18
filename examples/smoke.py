"""用无量纲测试向量验证输入校验与数值库能协同运行。"""

import numpy as np
from pydantic import FiniteFloat, TypeAdapter
from scipy.linalg import norm


if __name__ == "__main__":
    values = TypeAdapter(list[FiniteFloat]).validate_json("[3, 4]")
    length = norm(np.asarray(values))
    np.testing.assert_allclose(length, 5.0)
    print(f"Smoke test passed: norm([3, 4]) = {length}")
