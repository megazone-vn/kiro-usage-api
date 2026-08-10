"""
Kiro Usage Dashboard - Lambda Handler
Reads daily user reports from S3 and provides REST API endpoints.
"""

import os
import csv
import io
import json
from datetime import datetime, timedelta
from collections import defaultdict

import boto3

# Configuration
S3_LOCATION = os.environ.get("S3_LOCATION", "s3://qs-credit-usage-data/kiro-logs/")
AWS_REGION = os.environ.get("AWS_REGION", "us-east-1")

# Parse S3 location: s3://bucket/prefix/ → bucket, prefix
_s3_parts = S3_LOCATION.replace("s3://", "").strip("/").split("/", 1)
S3_BUCKET = _s3_parts[0]
S3_LOG_PREFIX = _s3_parts[1] + "/" if len(_s3_parts) > 1 else ""

# Auto-detect full prefix using Account ID
_account_id = boto3.client("sts", region_name=AWS_REGION).get_caller_identity()["Account"]
S3_PREFIX = f"{S3_LOG_PREFIX}AWSLogs/{_account_id}/KiroLogs/user_report/"

s3_client = boto3.client("s3", region_name=AWS_REGION)


def lambda_handler(event, context):
    """Main Lambda handler for API Gateway proxy integration."""
    path = event.get("path", "/")
    method = event.get("httpMethod", "GET")
    params = event.get("queryStringParameters") or {}

    # Route requests
    if path in ("/kiro/health", "/api/health"):
        return respond(200, health())
    elif path in ("/kiro/all", "/api/all"):
        return respond(200, all_data(params))
    elif path in ("/kiro/dashboard", "/api/dashboard"):
        return respond(200, dashboard_overview(params))
    elif (path in ("/kiro/users", "/api/users")) and method == "GET":
        return respond(200, list_users(params))
    elif (path.startswith("/kiro/users/") or path.startswith("/api/users/")) and method == "GET":
        user_id = path.split("/users/")[1]
        result = user_detail(user_id, params)
        if "error" in result:
            return respond(404, result)
        return respond(200, result)
    elif path in ("/kiro/report/daily", "/api/report/daily"):
        return respond(200, daily_report(params))
    elif path in ("/kiro/report/range", "/api/report/range"):
        if not params.get("from") or not params.get("to"):
            return respond(400, {"error": "Both 'from' and 'to' query params required (YYYY-MM-DD)"})
        return respond(200, range_report(params))
    else:
        return respond(404, {"error": "Not found", "path": path})


def respond(status_code, body):
    """Create API Gateway response."""
    return {
        "statusCode": status_code,
        "headers": {
            "Content-Type": "application/json",
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Methods": "GET,OPTIONS",
            "Access-Control-Allow-Headers": "Content-Type",
        },
        "body": json.dumps(body, default=str),
    }


# ─── CORE FUNCTIONS ───────────────────────────────────────────────────────────


def list_report_files(from_date=None, to_date=None):
    """List all user_report CSV files in S3, optionally filtered by date range."""
    paginator = s3_client.get_paginator("list_objects_v2")
    files = []

    for page in paginator.paginate(Bucket=S3_BUCKET, Prefix=S3_PREFIX):
        for obj in page.get("Contents", []):
            key = obj["Key"]
            if key.endswith(".csv"):
                try:
                    filename = key.split("/")[-1]
                    date_str = filename.split("_user_report_")[1][:8]
                    file_date = datetime.strptime(date_str, "%Y%m%d").date()

                    if from_date and file_date < from_date:
                        continue
                    if to_date and file_date > to_date:
                        continue

                    files.append({"key": key, "date": file_date, "size": obj["Size"]})
                except (IndexError, ValueError):
                    continue

    return sorted(files, key=lambda x: x["date"])


def read_csv_from_s3(key):
    """Read and parse a CSV file from S3."""
    response = s3_client.get_object(Bucket=S3_BUCKET, Key=key)
    content = response["Body"].read().decode("utf-8")
    reader = csv.DictReader(io.StringIO(content))
    return [row for row in reader]


def parse_report_row(row):
    """Parse a report row, converting types appropriately."""
    parsed = {}
    for key, value in row.items():
        if key is None:
            continue
        key = key.strip()
        if value is None:
            parsed[key] = None
            continue
        value = value.strip().strip('"')

        if key in ("Credits_Used", "Overage_Cap", "Overage_Credits_Used"):
            try:
                parsed[key] = round(float(value), 4)
            except ValueError:
                parsed[key] = 0.0
        elif key in ("Chat_Conversations", "Total_Messages", "auto_messages", "claude_opus_4.7_messages"):
            try:
                parsed[key] = int(float(value))
            except ValueError:
                parsed[key] = 0
        elif key in ("Overage_Enabled", "New_User"):
            parsed[key] = value.lower() == "true"
        else:
            parsed[key] = value

    return parsed


def load_all_reports(from_date=None, to_date=None):
    """Load all reports within the given date range."""
    files = list_report_files(from_date, to_date)
    all_records = []

    for f in files:
        rows = read_csv_from_s3(f["key"])
        for row in rows:
            parsed = parse_report_row(row)
            parsed["_file_date"] = f["date"].isoformat()
            all_records.append(parsed)

    return all_records


def _parse_date(value):
    """Parse a date string."""
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError:
        return None


# ─── API HANDLERS ─────────────────────────────────────────────────────────────


def health():
    return {"status": "ok", "timestamp": datetime.utcnow().isoformat()}


def all_data(params):
    """Return all data in one response."""
    from_date = _parse_date(params.get("from"))
    to_date = _parse_date(params.get("to"))
    user_filter = params.get("user", "")
    records = load_all_reports(from_date, to_date)

    if user_filter:
        records = [r for r in records if user_filter.lower() in (r.get("User_Email", "") or "").lower() or user_filter.lower() in (r.get("UserId", "") or "").lower()]

    # Dashboard overview
    unique_users = set()
    total_credits = 0.0
    total_messages = 0
    total_conversations = 0
    total_auto_messages = 0
    dates = set()

    for r in records:
        unique_users.add(r.get("UserId", ""))
        total_credits += r.get("Credits_Used", 0)
        total_messages += r.get("Total_Messages", 0)
        total_conversations += r.get("Chat_Conversations", 0)
        total_auto_messages += r.get("auto_messages", 0)
        dates.add(r.get("_file_date"))

    days_active = len(dates)

    # Users
    user_data = defaultdict(lambda: {
        "user_id": "", "email": "", "subscription_tier": "",
        "total_credits": 0.0, "total_messages": 0, "total_conversations": 0,
        "total_auto_messages": 0, "is_new_user": False, "_dates": set(),
        "daily_usage": [],
    })

    for r in records:
        uid = r.get("UserId", "unknown")
        u = user_data[uid]
        u["user_id"] = uid
        u["email"] = r.get("User_Email") or u["email"]
        u["subscription_tier"] = r.get("Subscription_Tier", "")
        u["total_credits"] += r.get("Credits_Used", 0)
        u["total_messages"] += r.get("Total_Messages", 0)
        u["total_conversations"] += r.get("Chat_Conversations", 0)
        u["total_auto_messages"] += r.get("auto_messages", 0)
        u["is_new_user"] = r.get("New_User", False) or u["is_new_user"]
        u["_dates"].add(r.get("_file_date"))
        u["daily_usage"].append({
            "date": r.get("_file_date"),
            "credits_used": r.get("Credits_Used", 0),
            "total_messages": r.get("Total_Messages", 0),
            "chat_conversations": r.get("Chat_Conversations", 0),
            "auto_messages": r.get("auto_messages", 0),
            "manual_messages": r.get("Total_Messages", 0) - r.get("auto_messages", 0),
        })

    users = []
    for uid, u in user_data.items():
        u_dates = sorted(u["_dates"])
        users.append({
            "user_id": u["user_id"],
            "email": u["email"],
            "subscription_tier": u["subscription_tier"],
            "total_credits": round(u["total_credits"], 4),
            "total_messages": u["total_messages"],
            "total_conversations": u["total_conversations"],
            "total_auto_messages": u["total_auto_messages"],
            "total_manual_messages": u["total_messages"] - u["total_auto_messages"],
            "days_active": len(u_dates),
            "first_seen": u_dates[0] if u_dates else None,
            "last_seen": u_dates[-1] if u_dates else None,
            "is_new_user": u["is_new_user"],
            "daily_usage": sorted(u["daily_usage"], key=lambda x: x["date"]),
        })

    users.sort(key=lambda x: x["total_credits"], reverse=True)

    return {
        "overview": {
            "total_users": len(unique_users),
            "total_credits_used": round(total_credits, 4),
            "total_messages": total_messages,
            "total_conversations": total_conversations,
            "total_auto_messages": total_auto_messages,
            "total_manual_messages": total_messages - total_auto_messages,
            "total_days_active": days_active,
            "avg_credits_per_day": round(total_credits / max(days_active, 1), 4),
            "avg_messages_per_day": round(total_messages / max(days_active, 1), 2),
            "date_range": {
                "from": min(dates) if dates else None,
                "to": max(dates) if dates else None,
            },
        },
        "users": users,
    }


def dashboard_overview(params):
    from_date = _parse_date(params.get("from"))
    to_date = _parse_date(params.get("to"))
    user_filter = params.get("user", "")
    records = load_all_reports(from_date, to_date)

    if user_filter:
        records = [r for r in records if user_filter.lower() in (r.get("User_Email", "") or "").lower() or user_filter.lower() in (r.get("UserId", "") or "").lower()]

    if not records:
        return {
            "total_users": 0, "total_credits_used": 0, "total_messages": 0,
            "total_conversations": 0, "total_auto_messages": 0,
            "total_days_active": 0, "avg_credits_per_day": 0,
            "avg_messages_per_day": 0, "date_range": {"from": None, "to": None},
        }

    unique_users = set()
    total_credits = 0.0
    total_messages = 0
    total_conversations = 0
    total_auto_messages = 0
    dates = set()

    for r in records:
        unique_users.add(r.get("UserId", ""))
        total_credits += r.get("Credits_Used", 0)
        total_messages += r.get("Total_Messages", 0)
        total_conversations += r.get("Chat_Conversations", 0)
        total_auto_messages += r.get("auto_messages", 0)
        dates.add(r.get("_file_date"))

    days_active = len(dates)

    return {
        "total_users": len(unique_users),
        "total_credits_used": round(total_credits, 4),
        "total_messages": total_messages,
        "total_conversations": total_conversations,
        "total_auto_messages": total_auto_messages,
        "total_manual_messages": total_messages - total_auto_messages,
        "total_days_active": days_active,
        "avg_credits_per_day": round(total_credits / max(days_active, 1), 4),
        "avg_messages_per_day": round(total_messages / max(days_active, 1), 2),
        "date_range": {
            "from": min(dates) if dates else None,
            "to": max(dates) if dates else None,
        },
    }


def list_users(params):
    from_date = _parse_date(params.get("from"))
    to_date = _parse_date(params.get("to"))
    records = load_all_reports(from_date, to_date)

    user_data = defaultdict(lambda: {
        "user_id": "", "email": "", "subscription_tier": "",
        "total_credits": 0.0, "total_messages": 0, "total_conversations": 0,
        "total_auto_messages": 0, "is_new_user": False, "_dates": set(),
    })

    for r in records:
        uid = r.get("UserId", "unknown")
        u = user_data[uid]
        u["user_id"] = uid
        u["email"] = r.get("User_Email") or u["email"]
        u["subscription_tier"] = r.get("Subscription_Tier", "")
        u["total_credits"] += r.get("Credits_Used", 0)
        u["total_messages"] += r.get("Total_Messages", 0)
        u["total_conversations"] += r.get("Chat_Conversations", 0)
        u["total_auto_messages"] += r.get("auto_messages", 0)
        u["is_new_user"] = r.get("New_User", False) or u["is_new_user"]
        u["_dates"].add(r.get("_file_date"))

    users = []
    for uid, u in user_data.items():
        dates = sorted(u["_dates"])
        users.append({
            "user_id": u["user_id"],
            "email": u["email"],
            "subscription_tier": u["subscription_tier"],
            "total_credits": round(u["total_credits"], 4),
            "total_messages": u["total_messages"],
            "total_conversations": u["total_conversations"],
            "total_auto_messages": u["total_auto_messages"],
            "total_manual_messages": u["total_messages"] - u["total_auto_messages"],
            "days_active": len(dates),
            "first_seen": dates[0] if dates else None,
            "last_seen": dates[-1] if dates else None,
            "is_new_user": u["is_new_user"],
        })

    users.sort(key=lambda x: x["total_credits"], reverse=True)
    return {"users": users, "total_count": len(users)}


def user_detail(user_id, params):
    from_date = _parse_date(params.get("from"))
    to_date = _parse_date(params.get("to"))
    records = load_all_reports(from_date, to_date)
    user_records = [r for r in records if r.get("UserId") == user_id]

    if not user_records:
        return {"error": "User not found"}

    daily_usage = []
    for r in sorted(user_records, key=lambda x: x.get("_file_date", "")):
        daily_usage.append({
            "date": r.get("_file_date"),
            "credits_used": r.get("Credits_Used", 0),
            "total_messages": r.get("Total_Messages", 0),
            "chat_conversations": r.get("Chat_Conversations", 0),
            "auto_messages": r.get("auto_messages", 0),
            "manual_messages": r.get("Total_Messages", 0) - r.get("auto_messages", 0),
            "overage_credits_used": r.get("Overage_Credits_Used", 0),
        })

    total_credits = sum(d["credits_used"] for d in daily_usage)
    total_messages = sum(d["total_messages"] for d in daily_usage)

    return {
        "user_id": user_id,
        "email": user_records[0].get("User_Email", ""),
        "subscription_tier": user_records[0].get("Subscription_Tier", ""),
        "profile_id": user_records[0].get("ProfileId", ""),
        "overage_cap": user_records[0].get("Overage_Cap", 0),
        "overage_enabled": user_records[0].get("Overage_Enabled", False),
        "summary": {
            "total_credits": round(total_credits, 4),
            "total_messages": total_messages,
            "total_conversations": sum(d["chat_conversations"] for d in daily_usage),
            "total_auto_messages": sum(d["auto_messages"] for d in daily_usage),
            "days_active": len(daily_usage),
            "avg_credits_per_day": round(total_credits / max(len(daily_usage), 1), 4),
            "avg_messages_per_day": round(total_messages / max(len(daily_usage), 1), 2),
        },
        "daily_usage": daily_usage,
    }


def daily_report(params):
    date_str = params.get("date")
    if date_str:
        target_date = _parse_date(date_str)
        if not target_date:
            return {"error": "Invalid date format. Use YYYY-MM-DD"}
    else:
        target_date = (datetime.utcnow() - timedelta(days=1)).date()

    records = load_all_reports(from_date=target_date, to_date=target_date)

    if not records:
        return {"date": target_date.isoformat(), "records": [], "summary": None}

    total_credits = sum(r.get("Credits_Used", 0) for r in records)
    total_messages = sum(r.get("Total_Messages", 0) for r in records)

    return {
        "date": target_date.isoformat(),
        "records": [
            {
                "user_id": r.get("UserId"),
                "email": r.get("User_Email", ""),
                "credits_used": r.get("Credits_Used", 0),
                "total_messages": r.get("Total_Messages", 0),
                "chat_conversations": r.get("Chat_Conversations", 0),
                "auto_messages": r.get("auto_messages", 0),
                "subscription_tier": r.get("Subscription_Tier", ""),
            }
            for r in records
        ],
        "summary": {
            "total_users": len(records),
            "total_credits": round(total_credits, 4),
            "total_messages": total_messages,
        },
    }


def range_report(params):
    from_date = _parse_date(params.get("from"))
    to_date = _parse_date(params.get("to"))
    records = load_all_reports(from_date, to_date)

    by_date = defaultdict(list)
    for r in records:
        by_date[r.get("_file_date")].append(r)

    daily_summaries = []
    for date_key in sorted(by_date.keys()):
        day_records = by_date[date_key]
        daily_summaries.append({
            "date": date_key,
            "total_users": len(day_records),
            "total_credits": round(sum(r.get("Credits_Used", 0) for r in day_records), 4),
            "total_messages": sum(r.get("Total_Messages", 0) for r in day_records),
            "total_conversations": sum(r.get("Chat_Conversations", 0) for r in day_records),
            "total_auto_messages": sum(r.get("auto_messages", 0) for r in day_records),
        })

    total_credits = sum(d["total_credits"] for d in daily_summaries)
    total_messages = sum(d["total_messages"] for d in daily_summaries)

    return {
        "from": from_date.isoformat(),
        "to": to_date.isoformat(),
        "total_days": len(daily_summaries),
        "summary": {
            "total_credits": round(total_credits, 4),
            "total_messages": total_messages,
            "total_conversations": sum(d["total_conversations"] for d in daily_summaries),
            "avg_credits_per_day": round(total_credits / max(len(daily_summaries), 1), 4),
        },
        "daily": daily_summaries,
    }
