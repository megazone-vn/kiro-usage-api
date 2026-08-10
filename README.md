# Kiro Usage Dashboard API

API để lấy thông tin usage của Kiro IDE từ S3 logs. Deploy trên AWS Lambda + API Gateway, bảo vệ bằng Cognito JWT auth.

---

## Deploy

### Yêu cầu
- AWS CLI
- Quyền deploy CloudFormation, Lambda, API Gateway, IAM, Cognito

### Bước 1: Lấy S3 Location từ Q Developer Console

Vào Q Developer Console → Settings → Kiro user activity report → copy giá trị **S3 location**.

Ví dụ: `s3://qs-credit-usage-data/kiro-logs/`

### Bước 2: Deploy CloudFormation

```bash
cd kiro/kiro-usage-api

aws cloudformation deploy \
  --template-file template.yaml \
  --stack-name kiro-dashboard-api \
  --capabilities CAPABILITY_NAMED_IAM \
  --parameter-overrides S3Location="s3://YOUR-BUCKET/YOUR-PREFIX/"
```

⚠️ Thay `s3://YOUR-BUCKET/YOUR-PREFIX/` bằng giá trị S3 location từ Q Developer Console.

### Bước 3: Upload Lambda code

```bash
zip lambda_package.zip lambda_function.py
aws lambda update-function-code \
  --function-name kiro-dashboard-api \
  --zip-file fileb://lambda_package.zip
rm lambda_package.zip
```

### Bước 4: Tạo user trong Cognito

Lấy User Pool ID từ stack outputs:
```bash
aws cloudformation describe-stacks --stack-name kiro-dashboard-api \
  --query "Stacks[0].Outputs[?OutputKey=='UserPoolId'].OutputValue" --output text
```

Tạo user:
```bash
aws cognito-idp admin-create-user \
  --user-pool-id <USER_POOL_ID> \
  --username user@company.com \
  --user-attributes Name=email,Value=user@company.com Name=email_verified,Value=true \
  --temporary-password "TempPass@123" \
  --message-action SUPPRESS

aws cognito-idp admin-set-user-password \
  --user-pool-id <USER_POOL_ID> \
  --username user@company.com \
  --password "YourPassword@123" \
  --permanent
```

---

## Cách gọi API

### Bước 1: Lấy JWT Token

Lấy Client ID từ stack outputs:
```bash
aws cloudformation describe-stacks --stack-name kiro-dashboard-api \
  --query "Stacks[0].Outputs[?OutputKey=='UserPoolClientId'].OutputValue" --output text
```

Lấy token:
```bash
TOKEN=$(aws cognito-idp initiate-auth \
  --auth-flow USER_PASSWORD_AUTH \
  --client-id <CLIENT_ID> \
  --auth-parameters USERNAME=<email>,PASSWORD=<password> \
  --region us-east-1 \
  --query "AuthenticationResult.IdToken" --output text)
```

### Bước 2: Gọi API

```bash
curl -H "Authorization: $TOKEN" "https://<API_URL>/prod/api/all"
```

Lấy API URL từ stack outputs:
```bash
aws cloudformation describe-stacks --stack-name kiro-dashboard-api \
  --query "Stacks[0].Outputs[?OutputKey=='ApiUrl'].OutputValue" --output text
```

### Lấy token bằng curl thuần (không cần AWS CLI)

```bash
curl -s -X POST "https://cognito-idp.us-east-1.amazonaws.com/" \
  -H "Content-Type: application/x-amz-json-1.1" \
  -H "X-Amz-Target: AWSCognitoIdentityProviderService.InitiateAuth" \
  -d '{"AuthFlow":"USER_PASSWORD_AUTH","ClientId":"<CLIENT_ID>","AuthParameters":{"USERNAME":"<email>","PASSWORD":"<password>"}}'
```

Response chứa `AuthenticationResult.IdToken` — dùng token đó trong header `Authorization`.

---

## Frontend gọi API (JavaScript)

```javascript
// Login lấy token
const response = await fetch("https://cognito-idp.us-east-1.amazonaws.com/", {
  method: "POST",
  headers: {
    "Content-Type": "application/x-amz-json-1.1",
    "X-Amz-Target": "AWSCognitoIdentityProviderService.InitiateAuth"
  },
  body: JSON.stringify({
    AuthFlow: "USER_PASSWORD_AUTH",
    ClientId: "<CLIENT_ID>",
    AuthParameters: { USERNAME: "email@example.com", PASSWORD: "password" }
  })
});
const { AuthenticationResult } = await response.json();
const token = AuthenticationResult.IdToken;

// Gọi API
const data = await fetch("https://<API_URL>/prod/api/all", {
  headers: { "Authorization": token }
}).then(res => res.json());
```

---

## Postman

1. Method: **GET**
2. URL: `https://<API_URL>/prod/api/all`
3. Tab **Authorization**:
   - Type: **Bearer Token**
   - Token: `<JWT token từ Cognito>`

---

## Endpoints

| Method | Endpoint | Mô tả |
|--------|----------|--------|
| GET | `/api/health` | Health check |
| GET | `/api/all` | Toàn bộ data (overview + users + daily usage) |
| GET | `/api/dashboard` | Tổng quan: credits, messages, users |
| GET | `/api/users` | Danh sách users + usage summary |
| GET | `/api/users/{user_id}` | Chi tiết 1 user + daily breakdown |
| GET | `/api/report/daily?date=YYYY-MM-DD` | Report 1 ngày cụ thể |
| GET | `/api/report/range?from=YYYY-MM-DD&to=YYYY-MM-DD` | Report khoảng thời gian |

### Query Parameters

| Param | Format | Mô tả |
|-------|--------|--------|
| `from` | `YYYY-MM-DD` | Ngày bắt đầu |
| `to` | `YYYY-MM-DD` | Ngày kết thúc |

Ví dụ: `/api/all?from=2026-05-18&to=2026-06-07`

---

## Response mẫu `/api/all`

```json
{
  "overview": {
    "total_users": 1,
    "total_credits_used": 602.01,
    "total_messages": 1865,
    "total_conversations": 14,
    "total_auto_messages": 1769,
    "total_manual_messages": 96,
    "total_days_active": 6,
    "avg_credits_per_day": 100.33,
    "avg_messages_per_day": 310.83,
    "date_range": { "from": "2026-05-18", "to": "2026-06-07" }
  },
  "users": [
    {
      "user_id": "uuid",
      "email": "user@company.com",
      "subscription_tier": "PRO",
      "total_credits": 602.01,
      "total_messages": 1865,
      "days_active": 6,
      "daily_usage": [
        { "date": "2026-05-18", "credits_used": 108.01, "total_messages": 261, "auto_messages": 261, "manual_messages": 0 }
      ]
    }
  ]
}
```

---

## Xóa tài nguyên

```bash
aws cloudformation delete-stack --stack-name kiro-dashboard-api --region us-east-1
```

---

## Tài nguyên AWS

| Tài nguyên | Tên | Mục đích |
|------------|-----|----------|
| Lambda | `kiro-dashboard-api` | Xử lý API logic |
| API Gateway | `kiro-dashboard-api` | REST endpoint |
| IAM Role | `kiro-dashboard-lambda-role` | Lambda đọc S3 |
| Cognito User Pool | `kiro-dashboard-users` | Quản lý user accounts |
| Cognito App Client | `kiro-dashboard-web` | Frontend authentication |

## Chi phí

Với dưới 50,000 users: **$0/tháng** (tất cả nằm trong free tier).
