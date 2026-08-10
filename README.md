# Kiro Usage Dashboard - Backend API

## Setup

```bash
cd backend
pip install -r requirements.txt
```

## Run locally

```bash
python app.py
```

Server starts at `http://localhost:5000`

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `S3_BUCKET` | `qs-credit-usage-data` | S3 bucket name |
| `S3_PREFIX` | `kiro-logs/AWSLogs/986026845672/KiroLogs/user_report/` | S3 prefix path |
| `AWS_REGION` | `us-east-1` | AWS region |
| `PORT` | `5000` | Server port |

## API Endpoints

### Health Check
```
GET /api/health
```

### Dashboard Overview
```
GET /api/dashboard?from=2026-05-01&to=2026-06-07
```

### List Users
```
GET /api/users?from=2026-05-01&to=2026-06-07
```

### User Detail
```
GET /api/users/{user_id}?from=2026-05-01&to=2026-06-07
```

### Daily Report
```
GET /api/report/daily?date=2026-06-07
```

### Range Report
```
GET /api/report/range?from=2026-05-18&to=2026-06-07
```

### Trends (for charts)
```
GET /api/report/trends?from=2026-05-01&to=2026-06-07
```
