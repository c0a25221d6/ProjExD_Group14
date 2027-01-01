"""③ 雲の動きと通過判定。

2層の雲（高層の巻雲・低層の積雲）の高さ変換、背景雲の時間の進め方、
カメラの海抜高度、降下中に機体が雲を通過しているかの判定を行う。
"""

# 雲の高さと厚さの基準値（単位はすべて m）
CUMULUS_M: float = 3000.0  # 低層（積雲）の中心の海抜高度 (m)
CIRRUS_M: float = 7000.0  # 高層（巻雲）の中心の海抜高度 (m)

# 各層の厚さの目安 (m)
# この値を大きくすると雲が厚くなり、機体が隠れている時間が長くなる
CIRRUS_THICKNESS_M: float = 800.0  # 高層（巻雲）の厚さ (m)
CUMULUS_THICKNESS_M: float = 400.0  # 低層（積雲）の厚さ (m)

# 共通側（engine.py）が使う2層の組。(中心の海抜 m, 厚さ m) を高層・低層の順で持つ
LAYERS: tuple[tuple[float, float], ...] = (
    (CIRRUS_M, CIRRUS_THICKNESS_M),
    (CUMULUS_M, CUMULUS_THICKNESS_M),
)

# 飛行時計が止まっている飛行段階の一覧
# これらの間だけ drift に時間を足す（上昇中などは飛行時計が進むため足さない）
DRIFT_PHASES: tuple[str, ...] = (
    "READY",
    "PAD",
    "DESCENT",
    "BREAKUP",
    "CAPTURED",
    "CRASH",
)


class CloudLayer:
    """1つの雲層を表し、km 変換と通過判定を行うクラス。"""

    def __init__(self, center_m: float, thickness_m: float) -> None:
        """雲層の中心海抜と厚さを設定する。

        Args:
            center_m: 雲の中心の海抜高度 (m)。
            thickness_m: 雲の中心から端までの厚さ (m)。
        """
        self.center_m: float = center_m
        self.thickness_m: float = thickness_m

    def get_height_km(self) -> float:
        """雲の中心高度を m から km 単位に変換して返す。"""
        # 1 km = 1000 m なので 1000.0 で割る
        return self.center_m / 1000.0

    def get_pass_pos(self, altitude: float) -> float | None:
        """機体がこの雲の中なら相対位置 (-1.0〜1.0)、外なら None を返す。

        中心を 0.0、中心より上を負、中心より下を正とする。

        Args:
            altitude: 機体の海抜高度 (m)。

        Returns:
            雲の中なら -1.0〜1.0 の相対位置、雲の外なら None。
        """
        # 厚さが 0 以下だと割り算できないため、雲の外として扱う
        if self.thickness_m <= 0.0:
            return None

        # 雲の上端と下端の海抜高度 (m) を求める
        top_m: float = self.center_m + self.thickness_m
        bottom_m: float = self.center_m - self.thickness_m

        # 機体が雲の上端〜下端の範囲外なら None を返す
        if altitude < bottom_m or altitude > top_m:
            return None

        # 中心からのずれを厚さで割って相対位置を求める
        # 上側を負、下側を正にするため (中心 - 機体の高度) の順で引く
        pos: float = (self.center_m - altitude) / self.thickness_m

        # 中心ちょうどで -0.0 になるのを防ぎ、きれいな 0.0 を返す
        if pos == 0.0:
            return 0.0
        return pos


def layer_heights() -> tuple[float, float]:
    """描画用の高さを低層、高層の順で km 単位で返す。"""
    # 定数（CUMULUS_M, CIRRUS_M）を変えても反映されるよう、毎回計算する
    low_cloud = CloudLayer(CUMULUS_M, CUMULUS_THICKNESS_M)
    high_cloud = CloudLayer(CIRRUS_M, CIRRUS_THICKNESS_M)
    # LAYERS は高層が先だが、描画用は「低層、高層」の順で返す
    return low_cloud.get_height_km(), high_cloud.get_height_km()


def update_drift(drift: float, dt: float, phase: str) -> float:
    """飛行段階に応じ、雲の描画に追加する累積秒数を返す。

    Args:
        drift: これまでに追加した秒数の合計 (秒)。
        dt: 前回の更新からの経過秒数 (秒)。
        phase: 現在の飛行段階（例: 'PAD', 'ASCENT', 'DESCENT'）。

    Returns:
        更新後の累積秒数 (秒)。
    """
    # 飛行時計が止まる段階（PAD や DESCENT など）だけ dt を足して二重計上を防ぐ
    if phase in DRIFT_PHASES and dt > 0.0:
        return drift + dt
    return drift


def camera_height(altitude: float, elevation: float, offset: float) -> float:
    """対地高度、発射場の標高、視点のずれからカメラの海抜 (m) を返す。

    Args:
        altitude: 機体の対地高度 (m)。
        elevation: 発射場の標高 (m)。
        offset: 機体とカメラの高さのずれ (m)。カメラが下にあると負の値になる。

    Returns:
        カメラ視点の海抜高度 (m)。
    """
    # 対地高度 + 発射場の標高 で機体の海抜を求め、さらに視点のずれを足す
    return altitude + elevation + offset


def cloud_pass(altitude: float) -> float | None:
    """機体の海抜 (m) を受け取り、雲の中での相対位置か、雲の外なら None を返す。

    Args:
        altitude: 機体の海抜高度 (m)。

    Returns:
        いずれかの雲層の中なら -1.0〜1.0 の値（中心は 0.0）。
        どちらの雲層の外にもいる場合だけ None。
    """
    # 高層・低層の2層を順番に調べる（1層目の外でも2層目を確認する）
    for center_m, thickness_m in LAYERS:
        layer = CloudLayer(center_m, thickness_m)
        pos = layer.get_pass_pos(altitude)
        # 中心の 0.0 も雲の中なので、if pos: ではなく is not None で判定する
        if pos is not None:
            return pos
    # 両方の雲の外にいるときだけ None を返す
    return None
