"""Explainable co-sell opportunity readiness checks and synthetic demo data."""

from typing import Any


DEMO_OPPORTUNITIES: list[dict[str, Any]] = [
    {
        "id": "DEMO-1001",
        "customerName": "Northstar Health",
        "title": "Clinical data platform modernization",
        "businessNeed": "Consolidate analytics workloads and reduce time to insight.",
        "awsServices": ["Amazon Redshift", "AWS Glue"],
        "stage": "Technical Validation",
        "closeDate": "2027-03-31",
        "nextStep": "Schedule architecture validation with the customer and AWS team.",
        "awsEngagement": "AWS account team introduced; solution review requested.",
        "estimatedMonthlyRevenue": 24000,
    },
    {
        "id": "DEMO-1002",
        "customerName": "BluePeak Manufacturing",
        "title": "Factory analytics pilot",
        "businessNeed": "",
        "awsServices": ["Amazon S3"],
        "stage": "Prospect",
        "closeDate": "",
        "nextStep": "",
        "awsEngagement": "",
        "estimatedMonthlyRevenue": 0,
    },
    {
        "id": "DEMO-1003",
        "customerName": "Cedarline Retail",
        "title": "E-commerce peak readiness",
        "businessNeed": "Improve checkout reliability during seasonal traffic.",
        "awsServices": [],
        "stage": "Qualified",
        "closeDate": "2027-02-15",
        "nextStep": "Share load-test plan and confirm success criteria.",
        "awsEngagement": "Partner manager is coordinating an AWS specialist.",
        "estimatedMonthlyRevenue": 12500,
    },
]


CHECKS = (
    ("customer", "Customer and opportunity identified", 10),
    ("need", "Customer business need documented", 20),
    ("solution", "AWS solution or services identified", 15),
    ("stage", "Sales stage selected", 10),
    ("close_date", "Target close date set", 10),
    ("next_step", "Specific next action recorded", 15),
    ("aws_engagement", "AWS engagement described", 10),
    ("value", "Estimated monthly value recorded", 10),
)


def analyze_opportunity(opportunity: dict[str, Any]) -> dict[str, Any]:
    """Return a weighted, explainable readiness score and actionable gaps."""
    values = {
        "customer": bool(str(opportunity.get("customerName", "")).strip())
        and bool(str(opportunity.get("title", "")).strip()),
        "need": bool(str(opportunity.get("businessNeed", "")).strip()),
        "solution": bool(opportunity.get("awsServices")),
        "stage": bool(str(opportunity.get("stage", "")).strip()),
        "close_date": bool(str(opportunity.get("closeDate", "")).strip()),
        "next_step": bool(str(opportunity.get("nextStep", "")).strip()),
        "aws_engagement": bool(str(opportunity.get("awsEngagement", "")).strip()),
        "value": _positive_number(opportunity.get("estimatedMonthlyRevenue")),
    }
    suggestions = {
        "customer": "Add the customer name and a concise opportunity title.",
        "need": "Describe the customer's problem or business outcome in one sentence.",
        "solution": "Identify the AWS service or solution relevant to the workload.",
        "stage": "Select the current sales stage.",
        "close_date": "Set a target close date and keep it current.",
        "next_step": "Record one specific, owner-friendly next action.",
        "aws_engagement": "Describe the AWS team or specialist involvement needed.",
        "value": "Add an estimated monthly AWS revenue value, even if it is an initial estimate.",
    }
    checks = []
    score = 0
    gaps = []
    for key, label, weight in CHECKS:
        passed = values[key]
        if passed:
            score += weight
        else:
            gaps.append(suggestions[key])
        checks.append(
            {
                "key": key,
                "label": label,
                "weight": weight,
                "passed": passed,
                "suggestion": None if passed else suggestions[key],
            }
        )

    if score >= 80:
        status = "Ready for review"
    elif score >= 55:
        status = "Needs attention"
    else:
        status = "Early stage"

    return {
        "score": score,
        "status": status,
        "checks": checks,
        "gaps": gaps,
        "opportunityId": opportunity.get("id", ""),
    }


def _positive_number(value: Any) -> bool:
    try:
        return float(value) > 0
    except (TypeError, ValueError):
        return False
