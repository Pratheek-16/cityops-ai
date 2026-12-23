"""Generate traffic speed and water pressure sensor readings with anomalies."""

import json
import random
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any


def generate_sensor_readings(
    count: int = 60, anomaly_rate: float = 0.15, seed: int = 42, output_path: Path | None = None
) -> list[dict[str, Any]]:
    """Generate synthetic traffic and water sensor readings."""
    rng = random.Random(seed)
    now = datetime.now(UTC).replace(tzinfo=None)
    readings: list[dict[str, Any]] = []

    for i in range(count):
        ward_num = (i % 12) + 1
        ward_id = f"W{ward_num:02d}"
        is_traffic = i % 2 == 0
        is_anomaly = rng.random() < anomaly_rate
        lat = round(17.6800 + ((ward_num - 1) // 4) * 0.040 + rng.uniform(-0.005, 0.005), 6)
        lon = round(83.1800 + ((ward_num - 1) % 4) * 0.060 + rng.uniform(-0.005, 0.005), 6)

        if is_traffic:
            value = round(rng.uniform(2.0, 8.0) if is_anomaly else rng.uniform(25.0, 52.0), 2)
            reason = "Severe congestion (<10 km/h)" if is_anomaly else None
            readings.append(
                {
                    "event_id": f"SEN-{i + 1:04d}",
                    "sensor_id": f"TRF-{ward_id}-{(i % 3) + 1}",
                    "sensor_type": "traffic",
                    "ward_id": ward_id,
                    "latitude": lat,
                    "longitude": lon,
                    "metric_name": "avg_speed_kmh",
                    "value": value,
                    "unit": "km/h",
                    "is_anomaly": is_anomaly,
                    "anomaly_reason": reason,
                    "recorded_at": (now - timedelta(minutes=rng.randint(1, 180))).isoformat(),
                }
            )
        else:
            value = round(rng.uniform(5.0, 14.0) if is_anomaly else rng.uniform(35.0, 58.0), 2)
            reason = "Sudden pressure drop (<15 psi)" if is_anomaly else None
            readings.append(
                {
                    "event_id": f"SEN-{i + 1:04d}",
                    "sensor_id": f"WAT-{ward_id}-{(i % 3) + 1}",
                    "sensor_type": "water",
                    "ward_id": ward_id,
                    "latitude": lat,
                    "longitude": lon,
                    "metric_name": "pressure_psi",
                    "value": value,
                    "unit": "psi",
                    "is_anomaly": is_anomaly,
                    "anomaly_reason": reason,
                    "recorded_at": (now - timedelta(minutes=rng.randint(1, 180))).isoformat(),
                }
            )

    if output_path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(readings, indent=2), encoding="utf-8")
    return readings


if __name__ == "__main__":
    recs = generate_sensor_readings(output_path=Path("data/sample_sensors.json"))
    print(f"Generated {len(recs)} sensor readings.")
