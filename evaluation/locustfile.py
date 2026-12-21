"""Locust load test for CityOps AI FastAPI endpoints."""

from locust import HttpUser, between, task


class CityOpsUser(HttpUser):
    wait_time = between(0.2, 1.0)

    @task(3)
    def list_incidents_bbox(self) -> None:
        self.client.get("/incidents?bbox=83.18,17.68,83.32,17.82&limit=200")

    @task(2)
    def submit_complaint(self) -> None:
        self.client.post(
            "/complaints",
            json={
                "text": "road meeda neellu aagipoyayi near hospital",
                "latitude": 17.3725,
                "longitude": 78.4625,
                "is_synthetic": True,
            },
        )

    @task(1)
    def health(self) -> None:
        self.client.get("/health")
