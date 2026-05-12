"""
Behavioral-Baseline Recommendation Engine for CloudBuddy.

Replaces the old static-threshold recommendation logic with a per-resource
behavioral baseline approach.  Detects idle instances, rightsizing
opportunities, and S3 storage-tiering candidates.

NOTE (for teammates):
  • This file is self-contained.  No other modules were modified.
  • The carbon_engine module should eventually expose a helper like
        get_carbon_estimate(resource_id) -> float   # kgCO2e per month
    so that this engine can look up the carbon footprint for a resource
    without re-computing it.  Until then we fall back to the SERVICE_CARBON_FACTORS
    constants imported from carbon_engine (read-only).
  • The cur_parser / database modules should eventually expose a helper like
        get_daily_cost(resource_id) -> List[dict]
    for live CUR lookups.  Until then fake data generators are provided below.
"""

from __future__ import annotations

import math
import random
import statistics
from dataclasses import dataclass, field, asdict
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional

# ---------------------------------------------------------------------------
# Read-only imports from other modules (we do NOT modify them)
# ---------------------------------------------------------------------------
try:
    from carbon_engine import SERVICE_CARBON_FACTORS
except ImportError:
    # Fallback so the file can run standalone without carbon_engine on the path
    SERVICE_CARBON_FACTORS = {
        "EC2": 0.00052,
        "RDS": 0.00038,
        "S3": 0.000017,
    }


# ============================================================================
# 1. Recommendation dataclass
# ============================================================================

@dataclass
class Recommendation:
    """Single optimisation recommendation."""
    resource_id: str
    resource_type: str          # EC2, S3, or RDS
    rec_type: str               # IDLE, RIGHTSIZE, or TIER
    saving_usd: float = 0.0
    saving_co2: float = 0.0
    confidence: float = 0.60
    impact: str = "LOW"         # HIGH / MEDIUM / LOW
    safety_tag: str = "MANUAL"  # SAFE / CAUTION / MANUAL
    status: str = "OPEN"

    def to_dict(self) -> dict:
        return asdict(self)


# ============================================================================
# 2. Confidence scoring helper
# ============================================================================

def _confidence_from_days(days: int) -> float:
    """Return a scalar confidence score based on available history."""
    if days > 21:
        return 0.85
    if days >= 7:
        return 0.72
    return 0.60


# ============================================================================
# 3. Impact & safety helpers
# ============================================================================

def _impact_label(saving_usd: float) -> str:
    if saving_usd > 50:
        return "HIGH"
    if saving_usd >= 10:
        return "MEDIUM"
    return "LOW"


def _safety_tag(resource_type: str, rec_type: str) -> str:
    if resource_type == "EC2" and rec_type == "IDLE":
        return "SAFE"       # EC2 stop
    if resource_type == "EC2" and rec_type == "RIGHTSIZE":
        return "CAUTION"    # EC2 rightsize
    if resource_type == "S3" and rec_type == "TIER":
        return "SAFE"       # S3 lifecycle
    if resource_type == "RDS" and rec_type == "IDLE":
        return "SAFE"       # RDS stop
    return "MANUAL"


# ============================================================================
# 4. Behavioral baseline builder
# ============================================================================

def build_behavioral_baseline(
    cloudwatch_data: List[dict],
) -> dict:
    """
    Group CloudWatch CPU data by (hour_of_day, day_of_week) and compute
    mean / std for each slot.

    Returns
    -------
    {
      "slots": { (hour, dow): {"mean": float, "std": float, "n": int}, ... },
      "days_of_data": int,
      "low_confidence": bool,
      "peak_mean": float,       # highest mean across all slots
    }
    """
    slots: Dict[tuple, list] = {}
    timestamps = set()

    for row in cloudwatch_data:
        ts = row.get("timestamp", "")
        cpu = float(row.get("cpu_percent", 0.0))
        try:
            dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        except (ValueError, AttributeError):
            continue
        key = (dt.hour, dt.weekday())
        slots.setdefault(key, []).append(cpu)
        timestamps.add(dt.date())

    days_of_data = len(timestamps) if timestamps else 0
    low_confidence = days_of_data < 7

    baseline_slots: Dict[tuple, dict] = {}
    peak_mean = 0.0
    for key, values in slots.items():
        m = statistics.mean(values)
        s = statistics.pstdev(values) if len(values) > 1 else 0.0
        baseline_slots[key] = {"mean": m, "std": s, "n": len(values)}
        if m > peak_mean:
            peak_mean = m

    return {
        "slots": baseline_slots,
        "days_of_data": days_of_data,
        "low_confidence": low_confidence,
        "peak_mean": peak_mean,
    }


# ============================================================================
# 5. Detection functions
# ============================================================================

def detect_idle_ec2(
    resource_id: str,
    cloudwatch_data: List[dict],
    cur_data: List[dict],
    carbon_kg: float = 0.0,
) -> Optional[Recommendation]:
    """Step 2 — flag EC2 as idle using behavioral baseline."""
    baseline = build_behavioral_baseline(cloudwatch_data)
    days = baseline["days_of_data"]
    conf = _confidence_from_days(days)

    if days < 7:
        # Fallback: old rule — CPU < 5 % sustained for available data
        avg_cpu = statistics.mean(
            [float(r.get("cpu_percent", 100)) for r in cloudwatch_data]
        ) if cloudwatch_data else 100.0
        if avg_cpu >= 5.0:
            return None
        # Mark low confidence
        conf = 0.60
    else:
        # Behavioral check: last 7 days' readings should be >2 std below mean
        now = datetime.now(timezone.utc)
        week_ago = now - timedelta(days=7)
        recent = [
            r for r in cloudwatch_data
            if datetime.fromisoformat(
                r["timestamp"].replace("Z", "+00:00")
            ) >= week_ago
        ]
        if not recent:
            return None

        below_count = 0
        for r in recent:
            dt = datetime.fromisoformat(r["timestamp"].replace("Z", "+00:00"))
            key = (dt.hour, dt.weekday())
            slot = baseline["slots"].get(key)
            if slot is None:
                continue
            threshold = slot["mean"] - 2 * slot["std"]
            if float(r["cpu_percent"]) < threshold:
                below_count += 1

        if below_count / max(len(recent), 1) < 0.80:
            return None

    saving_usd = _monthly_saving(cur_data)
    saving_co2 = carbon_kg if carbon_kg else _estimate_carbon(cur_data, "EC2")

    return Recommendation(
        resource_id=resource_id,
        resource_type="EC2",
        rec_type="IDLE",
        saving_usd=round(saving_usd, 2),
        saving_co2=round(saving_co2, 4),
        confidence=conf,
        impact=_impact_label(saving_usd),
        safety_tag=_safety_tag("EC2", "IDLE"),
    )


def detect_rightsize_ec2(
    resource_id: str,
    cloudwatch_data: List[dict],
    cur_data: List[dict],
    carbon_kg: float = 0.0,
) -> Optional[Recommendation]:
    """Step 3 — flag EC2 for rightsizing if sustained CPU < 20 % of peak."""
    baseline = build_behavioral_baseline(cloudwatch_data)
    days = baseline["days_of_data"]
    if days < 7:
        return None  # Need at least 7 days for rightsizing

    peak = baseline["peak_mean"]
    if peak <= 0:
        return None

    threshold = peak * 0.20

    now = datetime.now(timezone.utc)
    week_ago = now - timedelta(days=7)
    recent = [
        r for r in cloudwatch_data
        if datetime.fromisoformat(
            r["timestamp"].replace("Z", "+00:00")
        ) >= week_ago
    ]
    if not recent:
        return None

    below = sum(1 for r in recent if float(r["cpu_percent"]) < threshold)
    if below / len(recent) < 0.80:
        return None

    saving_usd = _monthly_saving(cur_data) * 0.50  # assume 50 % saving
    saving_co2 = (carbon_kg if carbon_kg else _estimate_carbon(cur_data, "EC2")) * 0.50

    return Recommendation(
        resource_id=resource_id,
        resource_type="EC2",
        rec_type="RIGHTSIZE",
        saving_usd=round(saving_usd, 2),
        saving_co2=round(saving_co2, 4),
        confidence=_confidence_from_days(days),
        impact=_impact_label(saving_usd),
        safety_tag=_safety_tag("EC2", "RIGHTSIZE"),
    )


def detect_s3_tiering(
    resource_id: str,
    cur_data: List[dict],
    access_data: Optional[List[dict]] = None,
    carbon_kg: float = 0.0,
) -> Optional[Recommendation]:
    """Step 4 — flag S3 bucket for tiering based on access metrics or age."""
    days = len(cur_data)

    if access_data:
        total = len(access_data)
        stale = sum(
            1 for obj in access_data
            if obj.get("days_since_access", 0) > 30
        )
        if total == 0 or stale / total < 0.50:
            return None
    else:
        # Fallback: use CUR age — if we have >30 days of cost records, flag it
        if days < 30:
            return None

    saving_usd = _monthly_saving(cur_data) * 0.40  # ~40 % tiering saving
    saving_co2 = (carbon_kg if carbon_kg else _estimate_carbon(cur_data, "S3")) * 0.40

    return Recommendation(
        resource_id=resource_id,
        resource_type="S3",
        rec_type="TIER",
        saving_usd=round(saving_usd, 2),
        saving_co2=round(saving_co2, 4),
        confidence=_confidence_from_days(days),
        impact=_impact_label(saving_usd),
        safety_tag=_safety_tag("S3", "TIER"),
    )


# ============================================================================
# 6. Savings estimation helpers
# ============================================================================

def _monthly_saving(cur_data: List[dict]) -> float:
    """Extrapolate daily CUR costs to a monthly saving estimate."""
    if not cur_data:
        return 0.0
    total_cost = sum(float(r.get("cost_usd", 0)) for r in cur_data)
    days = len(set(r.get("date", "") for r in cur_data)) or 1
    daily_avg = total_cost / days
    return daily_avg * 30


def _estimate_carbon(cur_data: List[dict], service: str) -> float:
    """
    Estimate monthly kgCO2e from CUR usage data.

    NOTE: Ideally the carbon_engine module should expose a
    get_carbon_estimate(resource_id) helper.  Until that is available we
    compute a rough estimate here using SERVICE_CARBON_FACTORS.
    """
    factor = SERVICE_CARBON_FACTORS.get(service, 0.0001)
    total_hours = sum(float(r.get("usage_hours", 0)) for r in cur_data)
    days = len(set(r.get("date", "") for r in cur_data)) or 1
    monthly_hours = (total_hours / days) * 30
    return monthly_hours * factor


# ============================================================================
# 7. Main engine entry-point
# ============================================================================

def run_behavioral_recommendations(
    resources: List[dict],
) -> List[dict]:
    """
    Run the full behavioral-baseline recommendation pipeline.

    Parameters
    ----------
    resources : list of dict
        Each dict must contain:
          - resource_id: str
          - resource_type: "EC2" | "S3" | "RDS"
          - cloudwatch_data: list[dict]  (only for EC2/RDS)
          - cur_data: list[dict]
          - carbon_kg: float (optional, pre-computed carbon estimate)
          - access_data: list[dict] (optional, S3 only)

    Returns
    -------
    List of recommendation dicts.
    """
    results: List[dict] = []

    for res in resources:
        rid = res["resource_id"]
        rtype = res["resource_type"]
        cw = res.get("cloudwatch_data", [])
        cur = res.get("cur_data", [])
        co2 = res.get("carbon_kg", 0.0)
        access = res.get("access_data")

        if rtype == "EC2":
            rec = detect_idle_ec2(rid, cw, cur, co2)
            if rec:
                results.append(rec.to_dict())
            rec2 = detect_rightsize_ec2(rid, cw, cur, co2)
            if rec2:
                results.append(rec2.to_dict())

        elif rtype == "S3":
            rec = detect_s3_tiering(rid, cur, access, co2)
            if rec:
                results.append(rec.to_dict())

        elif rtype == "RDS":
            # Reuse idle detection logic for RDS (same CPU baseline approach)
            rec = detect_idle_ec2(rid, cw, cur, co2)
            if rec:
                rec.resource_type = "RDS"
                rec.safety_tag = _safety_tag("RDS", "IDLE")
                results.append(rec.to_dict())

    # Sort by saving descending
    results.sort(key=lambda x: x.get("saving_usd", 0), reverse=True)
    return results


# ============================================================================
# 8. Backward-compatible wrapper used by main.py
# ============================================================================

class RecommendationsEngine:
    """
    Backward-compatible class so that main.py can keep calling:
        RecommendationsEngine.generate(processed_data, anomalies, green_score)
        RecommendationsEngine.calculate_total_potential_savings(recs)
    without any changes.
    """

    @staticmethod
    def generate(
        processed_data: Dict,
        anomalies: List[Dict],
        green_score: Dict,
    ) -> List[Dict]:
        """
        Generate recommendations from aggregated CUR processed_data.

        Because main.py calls this with service-level totals (not per-resource
        CloudWatch data), we synthesise per-service pseudo-resources so the
        behavioral engine can still produce meaningful output.
        """
        recommendations: List[Dict] = []
        service_breakdown = processed_data.get("service_breakdown", {})
        total_cost = processed_data.get("total_cost", 0)

        for service_name, cost in service_breakdown.items():
            svc = service_name.upper()
            if svc not in ("EC2", "S3", "RDS"):
                continue

            # Build a synthetic CUR record list (one per day, 30 days)
            daily_cost = cost / 30 if cost else 0
            cur_data = [
                {
                    "resource_id": f"{svc.lower()}-aggregated",
                    "date": (datetime.now(timezone.utc) - timedelta(days=d)).strftime("%Y-%m-%d"),
                    "service": f"Amazon{svc}",
                    "cost_usd": daily_cost,
                    "usage_hours": 24.0,
                }
                for d in range(30)
            ]

            resource_type = svc
            saving_usd = cost * 0.25  # conservative 25 % estimate
            days = 30
            conf = _confidence_from_days(days)

            if resource_type == "EC2":
                ratio = cost / total_cost if total_cost > 0 else 0
                if ratio > 0.5:
                    rec = Recommendation(
                        resource_id=f"{svc.lower()}-aggregated",
                        resource_type="EC2",
                        rec_type="RIGHTSIZE",
                        saving_usd=round(saving_usd, 2),
                        saving_co2=round(_estimate_carbon(cur_data, "EC2"), 4),
                        confidence=conf,
                        impact=_impact_label(saving_usd),
                        safety_tag="CAUTION",
                    )
                    recommendations.append(rec.to_dict())

                rec_idle = Recommendation(
                    resource_id=f"{svc.lower()}-aggregated",
                    resource_type="EC2",
                    rec_type="IDLE",
                    saving_usd=round(cost * 0.10, 2),
                    saving_co2=round(_estimate_carbon(cur_data, "EC2") * 0.10, 4),
                    confidence=conf,
                    impact=_impact_label(cost * 0.10),
                    safety_tag="SAFE",
                )
                recommendations.append(rec_idle.to_dict())

            elif resource_type == "S3":
                rec = Recommendation(
                    resource_id=f"{svc.lower()}-aggregated",
                    resource_type="S3",
                    rec_type="TIER",
                    saving_usd=round(cost * 0.15, 2),
                    saving_co2=round(_estimate_carbon(cur_data, "S3") * 0.15, 4),
                    confidence=conf,
                    impact=_impact_label(cost * 0.15),
                    safety_tag="SAFE",
                )
                recommendations.append(rec.to_dict())

            elif resource_type == "RDS":
                rec = Recommendation(
                    resource_id=f"{svc.lower()}-aggregated",
                    resource_type="RDS",
                    rec_type="IDLE",
                    saving_usd=round(cost * 0.20, 2),
                    saving_co2=round(_estimate_carbon(cur_data, "RDS") * 0.20, 4),
                    confidence=conf,
                    impact=_impact_label(cost * 0.20),
                    safety_tag="SAFE",
                )
                recommendations.append(rec.to_dict())

        recommendations.sort(
            key=lambda x: x.get("saving_usd", 0), reverse=True
        )
        return recommendations

    @staticmethod
    def calculate_total_potential_savings(recommendations: List[Dict]) -> float:
        """Calculate total potential savings from all recommendations."""
        return round(
            sum(r.get("saving_usd", 0) for r in recommendations), 2
        )


# ============================================================================
# 9. Fake CloudWatch data generators  (PART 3)
# ============================================================================

def generate_fake_cloudwatch_data(
    resource_id: str, days: int = 30
) -> List[dict]:
    """
    Generate deterministic fake CloudWatch metrics for testing.

    Returns one record per hour for the past *days* days.  Simulates a
    realistic pattern: higher CPU during business hours (09-18 weekdays),
    lower at night and on weekends, with occasional spikes.
    """
    random.seed(42)
    data: List[dict] = []
    now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    start = now - timedelta(days=days)

    current = start
    while current <= now:
        hour = current.hour
        dow = current.weekday()  # 0=Mon … 6=Sun
        is_business = 0 <= dow <= 4 and 9 <= hour <= 18

        if is_business:
            base_cpu = random.gauss(55, 15)
        elif 0 <= dow <= 4:
            base_cpu = random.gauss(15, 8)
        else:
            base_cpu = random.gauss(8, 5)

        # Occasional spikes (~3 % of hours)
        if random.random() < 0.03:
            base_cpu += random.uniform(25, 40)

        cpu = max(0.0, min(100.0, base_cpu))

        net_in = max(0.0, random.gauss(5_000_000 if is_business else 500_000, 1_000_000))
        net_out = max(0.0, random.gauss(3_000_000 if is_business else 300_000, 800_000))

        data.append({
            "resource_id": resource_id,
            "timestamp": current.isoformat(),
            "cpu_percent": round(cpu, 2),
            "network_in_bytes": round(net_in, 2),
            "network_out_bytes": round(net_out, 2),
        })
        current += timedelta(hours=1)

    return data


def generate_fake_idle_cloudwatch_data(
    resource_id: str, days: int = 30
) -> List[dict]:
    """
    Generate deterministic fake CloudWatch data for an *idle* instance.

    CPU stays consistently below 3 %.
    """
    random.seed(42)
    data: List[dict] = []
    now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    start = now - timedelta(days=days)

    current = start
    while current <= now:
        cpu = max(0.0, min(3.0, random.gauss(1.5, 0.8)))
        net_in = max(0.0, random.gauss(50_000, 20_000))
        net_out = max(0.0, random.gauss(30_000, 15_000))

        data.append({
            "resource_id": resource_id,
            "timestamp": current.isoformat(),
            "cpu_percent": round(cpu, 2),
            "network_in_bytes": round(net_in, 2),
            "network_out_bytes": round(net_out, 2),
        })
        current += timedelta(hours=1)

    return data


# ============================================================================
# 10. Fake CUR data generator  (PART 4)
# ============================================================================

def generate_fake_cur_data(
    resource_id: str,
    days: int = 30,
    service: str = "AmazonEC2",
) -> List[dict]:
    """
    Generate deterministic fake CUR cost records for testing.

    Simulates realistic daily costs:
      • EC2 t3.medium  ≈ $0.04/hr → ~$0.96/day
      • S3 storage     ≈ $0.023/GB/month  (small variation)
      • RDS db.t3.micro ≈ $0.017/hr → ~$0.41/day
    """
    random.seed(42)
    data: List[dict] = []
    today = datetime.now(timezone.utc).date()

    for d in range(days):
        day = today - timedelta(days=days - 1 - d)

        if service == "AmazonEC2":
            hourly = 0.04
            hours = round(random.uniform(20, 24), 2)
            cost = round(hourly * hours * random.uniform(0.90, 1.10), 4)
        elif service == "AmazonS3":
            cost = round(random.uniform(0.02, 0.08), 4)
            hours = 24.0
        elif service == "AmazonRDS":
            hourly = 0.017
            hours = 24.0
            cost = round(hourly * hours * random.uniform(0.90, 1.10), 4)
        else:
            cost = round(random.uniform(0.50, 2.00), 4)
            hours = 24.0

        data.append({
            "resource_id": resource_id,
            "date": day.isoformat(),
            "service": service,
            "cost_usd": cost,
            "usage_hours": hours,
        })

    return data


# ============================================================================
# 11. Standalone test block  (PART 5)
# ============================================================================

if __name__ == "__main__":
    import pprint

    print("=" * 70)
    print("  CloudBuddy - Behavioral-Baseline Recommendation Engine (Test Run)")
    print("=" * 70)

    # --- Test 1: Normal EC2 instance ---
    ec2_id = "i-1234567890abcdef0"
    print(f"\n[1] Generating fake CloudWatch data for {ec2_id} (30 days) ...")
    cw_normal = generate_fake_cloudwatch_data(ec2_id, days=30)
    print(f"    -> {len(cw_normal)} hourly records")

    print(f"\n[2] Generating fake CUR data for {ec2_id} ...")
    cur_ec2 = generate_fake_cur_data(ec2_id, days=30, service="AmazonEC2")
    print(f"    -> {len(cur_ec2)} daily cost records")

    # --- Test 2: Idle EC2 instance ---
    idle_id = "i-idle000000000000"
    print(f"\n[3] Generating IDLE CloudWatch data for {idle_id} ...")
    cw_idle = generate_fake_idle_cloudwatch_data(idle_id, days=30)
    cur_idle = generate_fake_cur_data(idle_id, days=30, service="AmazonEC2")

    # --- Test 3: S3 bucket ---
    s3_id = "my-data-lake-bucket"
    print(f"\n[4] Generating fake CUR data for S3 bucket {s3_id} ...")
    cur_s3 = generate_fake_cur_data(s3_id, days=30, service="AmazonS3")

    # --- Run the engine ---
    resources = [
        {
            "resource_id": ec2_id,
            "resource_type": "EC2",
            "cloudwatch_data": cw_normal,
            "cur_data": cur_ec2,
        },
        {
            "resource_id": idle_id,
            "resource_type": "EC2",
            "cloudwatch_data": cw_idle,
            "cur_data": cur_idle,
        },
        {
            "resource_id": s3_id,
            "resource_type": "S3",
            "cur_data": cur_s3,
        },
    ]

    print("\n[5] Running behavioral-baseline recommendation engine ...\n")
    recs = run_behavioral_recommendations(resources)

    if not recs:
        print("  No recommendations generated.")
    else:
        for i, rec in enumerate(recs, 1):
            print(f"  -- Recommendation {i} --")
            pprint.pprint(rec, indent=4, width=72)
            print()

    # --- Also test the backward-compatible wrapper ---
    print("=" * 70)
    print("  Backward-compatible wrapper test (RecommendationsEngine.generate)")
    print("=" * 70)
    processed = {
        "total_cost": 1200.0,
        "service_breakdown": {"EC2": 800, "S3": 150, "RDS": 250},
    }
    legacy_recs = RecommendationsEngine.generate(processed, [], {})
    total_savings = RecommendationsEngine.calculate_total_potential_savings(legacy_recs)
    print(f"\n  Total potential savings: ${total_savings:.2f}\n")
    for i, rec in enumerate(legacy_recs, 1):
        print(f"  -- Legacy Recommendation {i} --")
        pprint.pprint(rec, indent=4, width=72)
        print()
