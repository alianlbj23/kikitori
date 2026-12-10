"""最小成本一對一配對（匈牙利演算法，O(n²m)）。

位於 speakers 模組的工具層：回頭修正時把重新分群得到的群對應回現有的說話者編號，讓編號
維持不變（`tracker.py`）。說話者最多 6 人，矩陣很小；自己實作是為了不為一個函式新增 scipy
依賴（scipy 的 `linear_sum_assignment` 結果相同，測試用暴力法驗證）。
"""

import math

import numpy as np
import numpy.typing as npt


def min_cost_matching(cost: npt.ArrayLike) -> list[tuple[int, int]]:
    """讓總成本最小的一對一配對。

    列與欄數量不同時，較少的一邊全部配對、較多的一邊有些不配對。

    Args:
        cost: 二維的成本矩陣（列 × 欄），值必須是有限數。

    Returns:
        (列, 欄) 配對，依列排序；長度為 min(列數, 欄數)。

    Raises:
        ValueError: 不是二維，或含 NaN／inf。
    """
    matrix = np.asarray(cost, dtype=np.float64)
    if matrix.ndim != 2:
        raise ValueError(f"cost must be 2-D, got shape {matrix.shape}")
    if not np.all(np.isfinite(matrix)):
        raise ValueError("cost contains NaN or inf")
    rows, cols = matrix.shape
    if rows == 0 or cols == 0:
        return []
    if rows > cols:
        return sorted((r, c) for c, r in _solve(matrix.T))
    return _solve(matrix)


def _solve(a: npt.NDArray[np.float64]) -> list[tuple[int, int]]:
    """列數 ≤ 欄數的情況：每列找一欄。以對偶變數（u, v）逐列擴增最短增廣路徑。"""
    n, m = a.shape
    u = [0.0] * (n + 1)
    v = [0.0] * (m + 1)
    owner = [0] * (m + 1)  # owner[j]：配到欄 j 的列（1 起算，0 = 沒有）
    way = [0] * (m + 1)
    for i in range(1, n + 1):
        owner[0] = i
        j0 = 0
        best = [math.inf] * (m + 1)
        used = [False] * (m + 1)
        while True:
            used[j0] = True
            i0 = owner[j0]
            delta = math.inf
            j1 = 0
            for j in range(1, m + 1):
                if used[j]:
                    continue
                reduced = a[i0 - 1, j - 1] - u[i0] - v[j]
                if reduced < best[j]:
                    best[j] = reduced
                    way[j] = j0
                if best[j] < delta:
                    delta = best[j]
                    j1 = j
            for j in range(m + 1):
                if used[j]:
                    u[owner[j]] += delta
                    v[j] -= delta
                else:
                    best[j] -= delta
            j0 = j1
            if owner[j0] == 0:
                break
        while j0:
            j1 = way[j0]
            owner[j0] = owner[j1]
            j0 = j1
    return sorted((owner[j] - 1, j - 1) for j in range(1, m + 1) if owner[j])
