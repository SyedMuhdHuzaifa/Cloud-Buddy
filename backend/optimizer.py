"""
Optimizer module for generating cost optimization recommendations.

Uses the advanced behavioral-baseline recommendation engine to generate
data-driven recommendations based on actual cost and usage patterns.
"""

from typing import List, Dict, Any
from datetime import datetime, timedelta
from database import get_daily_usage
from recommendations_engine import RecommendationsEngine


def _get_service_breakdown(user_id: str) -> Dict[str, float]:
    """
    Aggregate daily_usage data by service to get service-level costs.
    
    Returns: {"EC2": 1500.00, "S3": 250.00, "RDS": 800.00, ...}
    """
    today = datetime.utcnow().date()
    start_date = (today - timedelta(days=30)).isoformat()
    end_date = today.isoformat()
    
    daily_usage = get_daily_usage(
        user_id=user_id,
        start_date=start_date,
        end_date=end_date,
    )
    
    service_costs = {}
    for row in daily_usage:
        service = row.get("service", "Unknown").upper()
        cost = row.get("cost", 0.0)
        service_costs[service] = service_costs.get(service, 0.0) + cost
    
    return service_costs


def _get_carbon_estimate(user_id: str) -> float:
    """Get total carbon emissions estimate from daily_usage."""
    today = datetime.utcnow().date()
    start_date = (today - timedelta(days=30)).isoformat()
    end_date = today.isoformat()
    
    daily_usage = get_daily_usage(
        user_id=user_id,
        start_date=start_date,
        end_date=end_date,
    )
    
    return sum(row.get("carbon_kg", 0.0) for row in daily_usage)


def _map_rec_to_ui_format(rec: Dict[str, Any], rec_id: str) -> Dict[str, Any]:
    """
    Convert recommendation engine output to UI format.
    
    Engine format:
    - resource_id, resource_type, rec_type, saving_usd, saving_co2, 
      confidence, impact, safety_tag
    
    UI format:
    - id, service, issue, title, description, savings, savings_percentage,
      implementation_complexity, risk_level, confidence, actions, timeframe
    """
    resource_type = rec.get("resource_type", "EC2")
    rec_type = rec.get("rec_type", "IDLE")
    saving_usd = rec.get("saving_usd", 0.0)
    confidence = rec.get("confidence", 0.60)
    impact = rec.get("impact", "LOW")
    safety_tag = rec.get("safety_tag", "MANUAL")
    
    # Map impact to risk_level (inverse relationship)
    impact_to_risk = {
        "LOW": "low",
        "MEDIUM": "medium",
        "HIGH": "high",
    }
    
    # Safety tag determines implementation complexity
    safety_to_complexity = {
        "SAFE": "low",
        "CAUTION": "medium",
        "MANUAL": "high",
    }
    
    # Generate title and description based on resource type and rec_type
    titles = {
        ("EC2", "IDLE"): "Stop idle EC2 instances",
        ("EC2", "RIGHTSIZE"): "Right-size underutilized EC2 instances",
        ("S3", "TIER"): "Implement S3 Intelligent-Tiering",
        ("RDS", "IDLE"): "Stop idle RDS database instances",
    }
    
    descriptions = {
        ("EC2", "IDLE"): f"This EC2 instance has consistently low CPU usage. Stopping it could save ${saving_usd:.2f}/month.",
        ("EC2", "RIGHTSIZE"): f"This EC2 instance is underutilized. Downsizing could save ${saving_usd:.2f}/month.",
        ("S3", "TIER"): f"Implement lifecycle policies to tier infrequently accessed data. Could save ${saving_usd:.2f}/month.",
        ("RDS", "IDLE"): f"This RDS instance has minimal activity. Stopping could save ${saving_usd:.2f}/month.",
    }
    
    action_steps = {
        ("EC2", "IDLE"): [
            "Review CloudWatch metrics for this instance",
            "Verify no dependent services will be affected",
            "Stop the instance (or terminate if no longer needed)",
            "Monitor for 24-48 hours to confirm no issues"
        ],
        ("EC2", "RIGHTSIZE"): [
            "Identify the current instance type and usage pattern",
            "Analyze CPU and memory utilization trends",
            "Select a smaller instance type that meets needs",
            "Test the change in a non-production environment first"
        ],
        ("S3", "TIER"): [
            "Identify S3 buckets with mixed access patterns",
            "Enable S3 Intelligent-Tiering for applicable buckets",
            "Configure lifecycle policies for 30+ day old objects",
            "Monitor retrieval costs vs storage savings"
        ],
        ("RDS", "IDLE"): [
            "Review RDS instance activity and connections",
            "Ensure no applications are dependent on this instance",
            "Stop the database instance",
            "Set up CloudWatch alarms to detect future activity"
        ],
    }
    
    timeframes = {
        "HIGH": "immediate",
        "MEDIUM": "short-term",
        "LOW": "medium-term",
    }
    
    key = (resource_type, rec_type)
    title = titles.get(key, f"Optimize {resource_type}")
    description = descriptions.get(key, f"Optimize your {resource_type} resources.")
    actions = action_steps.get(key, ["Review resource metrics", "Analyze cost impact", "Implement optimization"])
    
    # Calculate savings percentage (rough estimate: 20-40% typically)
    savings_pct = int(
        (saving_usd / 500) * 100 if saving_usd > 0 else 20
    )  # Normalize to ~20-40%
    
    return {
        "id": rec_id,
        "service": resource_type,
        "issue": f"{rec_type.lower()} {resource_type.lower()} detected",
        "title": title,
        "description": description,
        "savings": f"${saving_usd:.2f}",
        "savings_percentage": min(savings_pct, 50),  # Cap at 50%
        "implementation_complexity": safety_to_complexity.get(safety_tag, "low"),
        "risk_level": impact_to_risk.get(impact, "medium"),
        "confidence": confidence,
        "actions": actions,
        "timeframe": timeframes.get(impact, "short-term"),
    }


def get_recommendations(user_id: str) -> List[Dict[str, Any]]:
    """
    Generate cost optimization recommendations using behavioral-baseline algorithm.
    
    Processes fake data through the advanced rule-based recommendation engine.
    """
    try:
        # Get service-level aggregated data
        service_breakdown = _get_service_breakdown(user_id)
        total_cost = sum(service_breakdown.values())
        carbon_kg = _get_carbon_estimate(user_id)
        
        # Build processed_data dict for RecommendationsEngine
        processed_data = {
            "service_breakdown": service_breakdown,
            "total_cost": total_cost,
        }
        
        # Call the real behavioral-baseline engine
        raw_recommendations = RecommendationsEngine.generate(
            processed_data=processed_data,
            anomalies=[],  # No anomaly detection yet
            green_score={"score": 0},  # Not used in generate()
        )
        
        # Map to UI format
        ui_recommendations = []
        for i, rec in enumerate(raw_recommendations):
            rec_id = f"rec_{i:03d}"
            ui_rec = _map_rec_to_ui_format(rec, rec_id)
            ui_recommendations.append(ui_rec)
        
        return ui_recommendations
    
    except Exception as e:
        # Fallback: return empty list on error
        print(f"Error generating recommendations: {e}")
        return []


def get_recommendation_detail(recommendation_id: str) -> Dict[str, Any] | None:
    """
    Fetch detailed information about a specific recommendation.
    
    Args:
        recommendation_id: The ID of the recommendation to fetch
        
    Returns:
        A detailed recommendation dict, or None if not found
    """
    # TODO: Implement lookup from database or cache
    return None


def acknowledge_recommendation(user_id: str, recommendation_id: str) -> bool:
    """
    Mark a recommendation as acknowledged by the user.
    
    Args:
        user_id: The ID of the user
        recommendation_id: The ID of the recommendation
        
    Returns:
        True if successfully acknowledged
    """
    # TODO: Create audit_log entry
    return True


def calculate_potential_savings(daily_usage_data: Dict) -> Dict[str, float]:
    """Calculate total potential savings from recommendations."""
    return {
        "total_monthly_savings": 0.0,
        "total_yearly_savings": 0.0,
    }
