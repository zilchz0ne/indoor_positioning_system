from collections import deque
from typing import Dict, Any, Optional
import numpy as np
from scipy.optimize import least_squares
from solver.distance import rssi_to_distance


class TrilaterationSolver:
    def __init__(self, anchors: Dict[str, Dict[str, Any]], platform_ft: float, rssi_window: int = 5, **kwargs):
        self.anchors = anchors
        self.platform_ft = platform_ft
        self.rssi_window = rssi_window
        self.last_known_pos: Dict[str, list[float]] = {}
        # Rolling RSSI buffer per target & anchor: { target_id: { mac: deque } }
        self.rssi_history: Dict[str, Dict[str, deque]] = {}

    def solve(self, shared_rssi: Dict[str, Dict[str, Optional[int]]], target_id: str = "T1") -> Optional[Dict[str, Any]]:
        target_rssi = shared_rssi.get(target_id)
        if not target_rssi:
            return None

        if target_id not in self.rssi_history:
            self.rssi_history[target_id] = {}

        active = [(mac, cfg) for mac, cfg in self.anchors.items() if target_rssi.get(mac) is not None]
        if len(active) < 3:
            return None

        anchor_coords = []
        distances = []

        for mac, cfg in active:
            raw_rssi = target_rssi[mac]
            buf = self.rssi_history[target_id].setdefault(mac, deque(maxlen=self.rssi_window))
            buf.append(raw_rssi)

            # Median filter kills sudden multipath spikes
            smooth_rssi = float(np.median(buf))
            dist = rssi_to_distance(smooth_rssi, cfg["tx"], cfg["n"])
            anchor_coords.append((cfg["x"], cfg["y"]))
            distances.append(dist)

        initial_guess = self.last_known_pos.get(
            target_id,
            [self.platform_ft / 2.0, self.platform_ft / 2.0]
        )

        def residuals(pos):
            x, y = pos
            return [np.hypot(x - ax, y - ay) - d for (ax, ay), d in zip(anchor_coords, distances)]

        # Clamp solution inside platform bounds & use robust loss
        result = least_squares(
            residuals,
            initial_guess,
            bounds=([0.0, 0.0], [self.platform_ft, self.platform_ft]),
            loss="soft_l1",
        )
        raw_x = round(float(result.x[0]), 2)
        raw_y = round(float(result.x[1]), 2)

        self.last_known_pos[target_id] = [raw_x, raw_y]

        return {
            "target_id": target_id,
            "x": raw_x,
            "y": raw_y
        }
