from datetime import date, timedelta
from typing import Dict, List

from aws_collector import collect_service_forecasts, collect_service_usage
from carbon_engine import calculate_carbon_for_row, estimate_carbon_kg
from database import (
    insert_daily_usage,
    insert_forecast,
    clear_daily_usage,
    clear_forecasts,
)


def run_data_sync(user_id: str, region: str = "us-east-1", lookback_days: int = 30) -> Dict:
    """Run the full ETL sync flow for a user and persist results to SQLite."""
    try:
        usage_by_service = collect_service_usage(user_id, region=region, days=lookback_days)
        print(f"Usage collected: {usage_by_service}")
    except Exception as e:
        print(f"Usage collection failed: {e}")
        usage_by_service = {}
    
    try:
        forecast_by_service = collect_service_forecasts(user_id, region=region, days=lookback_days)
        print(f"Forecast collected: {forecast_by_service}")
    except Exception as e:
        print(f"Forecast failed: {e}")
        forecast_by_service = {}

    summary: Dict[str, Dict[str, float]] = {}

    # Clear old data before inserting fresh sync
    clear_daily_usage(user_id)
    clear_forecasts(user_id)

    for service, usage_rows in usage_by_service.items():
        carbon_value = estimate_carbon_kg(usage_rows, region=region)
        summary[service] = {
            "usage_rows": len(usage_rows),
            "carbon_estimated_kg": carbon_value,
        }

        for row in usage_rows:
            row_carbon = calculate_carbon_for_row(row, region=region)
            insert_daily_usage(
                user_id=user_id,
                date=str(row["date"]),
                service=service,
                cost=row["cost"],
                usage=row["usage"],
                usage_units=row["usage_units"],
                carbon_kg=row_carbon,
                region=region,
            )

    for service, forecast_rows in forecast_by_service.items():
        for row in forecast_rows:
            insert_forecast(
                user_id=user_id,
                forecast_date=str(row["forecast_date"]),
                service=service,
                mean_value=row["mean_value"],
                lower_bound=row["lower_bound"],
                upper_bound=row["upper_bound"],
                region=region,
            )

    print(f"Sync completed. Summary: {summary}")
    return {
        "status": "success",
        "region": region,
        "lookback_days": lookback_days,
        "services_synced": list(usage_by_service.keys()),
        "summary": summary,
    }


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Sync AWS usage forecasts and carbon data.")
    parser.add_argument("--user-id", required=True, help="User ID to sync data for")
    parser.add_argument("--region", default="us-east-1", help="AWS region to target")
    parser.add_argument("--days", type=int, default=30, help="Number of past days to collect")
    args = parser.parse_args()

    result = run_data_sync(user_id=args.user_id, region=args.region, lookback_days=args.days)
    print(result)
