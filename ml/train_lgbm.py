"""
LightGBM Training Script
Pulls labeled samples from the DB (TrainingLabel table) and trains the model.

Usage:
    python train_lgbm.py --backend-url http://localhost:8000 --token YOUR_TOKEN

The 70B offline analysis labels sessions in the TrainingLabel table.
This script then trains LightGBM on those labels and hot-reloads the model service.
"""
import asyncio
import argparse
import json
import httpx
import sys

LGBM_SERVICE_URL = "http://localhost:8003"
BACKEND_URL = "http://localhost:8000"


async def fetch_training_data(backend_url: str, token: str) -> list[dict]:
    """Fetch labeled training samples from the backend."""
    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.get(
            f"{backend_url}/api/training/labels",
            headers={"Authorization": f"Bearer {token}"}
        )
        resp.raise_for_status()
        return resp.json()


async def train(backend_url: str, token: str, n_estimators: int = 500):
    print("📥 Fetching training labels...")
    try:
        samples = await fetch_training_data(backend_url, token)
        print(f"   Got {len(samples)} labeled samples")
    except Exception as e:
        print(f"❌ Failed to fetch labels: {e}")
        sys.exit(1)

    if len(samples) < 10:
        print("❌ Need at least 10 labeled samples. Run the 70B labeler first.")
        sys.exit(1)

    print(f"🧠 Training LightGBM with {len(samples)} samples...")
    async with httpx.AsyncClient(timeout=120.0) as client:
        resp = await client.post(
            f"{LGBM_SERVICE_URL}/train",
            json={"samples": samples, "n_estimators": n_estimators}
        )
        result = resp.json()

    if result.get("ok"):
        print(f"✅ Model trained successfully!")
        print(f"   Samples: {result['samples']}")
        print(f"   Top features:")
        for feat, imp in result.get("topFeatures", [])[:5]:
            print(f"      {feat}: {imp:.1f}")
    else:
        print(f"❌ Training failed: {result}")


def main():
    parser = argparse.ArgumentParser(description="Train Trackerr LightGBM model")
    parser.add_argument("--backend-url", default=BACKEND_URL)
    parser.add_argument("--token", required=True, help="JWT auth token")
    parser.add_argument("--n-estimators", type=int, default=500)
    args = parser.parse_args()

    asyncio.run(train(args.backend_url, args.token, args.n_estimators))


if __name__ == "__main__":
    main()
