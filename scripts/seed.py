"""Seed an empty, isolated demo instance only. Never imported by the agent."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import httpx


def seed():
    today = datetime.now(ZoneInfo("America/Sao_Paulo")).date()
    with httpx.Client(base_url="http://127.0.0.1:18761", trust_env=False) as api:
        for resource in ("professionals", "clients", "appointments"):
            if api.get("/" + resource).raise_for_status().json()["total"]:
                raise SystemExit("Refusing to seed a non-empty API.")

        def create(path, **data):
            return api.post("/" + path, json=data).raise_for_status().json()["id"]

        ana, bruno = [
            create("professionals", name=name, specialty=field, work_days=list(range(7)))
            for name, field in [("Ana Luz", "Cardiologia"), ("Bruno Sol", "Dermatologia")]
        ]
        slots = [(ana, 1, 9), (ana, 1, 10), (bruno, 1, 9), (ana, 1, 11), (ana, 2, 9)]
        for i, (person, days, hour) in enumerate(slots):
            client = create("clients", name=f"Demo {i}", email=f"demo{i}@example.org")
            start = f"{today + timedelta(days=days)}T{hour:02}:00:00"
            booking = create("appointments", professional_id=person, client_id=client, start=start)
            if i == 3:
                create(f"appointments/{booking}/cancel")
        print("Synthetic fixture ready", today)


if __name__ == "__main__":
    seed()
