#!/bin/bash
set -e

STACK_NAME="kiro-dashboard-api"
REGION="us-east-1"
FUNCTION_NAME="kiro-dashboard-api"

echo "═══════════════════════════════════════════════════"
echo "  Kiro Dashboard API - Deploy Script"
echo "═══════════════════════════════════════════════════"

# Step 1: Create CloudFormation stack
echo ""
echo "📦 Step 1: Deploying CloudFormation stack..."
aws cloudformation deploy \
  --template-file template.yaml \
  --stack-name $STACK_NAME \
  --capabilities CAPABILITY_NAMED_IAM \
  --region $REGION \
  --no-fail-on-empty-changeset

echo "✅ Stack deployed successfully!"

# Step 2: Package Lambda code and update function
echo ""
echo "📦 Step 2: Packaging Lambda function code..."

# Create a zip file with lambda code
rm -f lambda_package.zip
zip lambda_package.zip lambda_function.py

echo "🚀 Step 3: Updating Lambda function code..."
aws lambda update-function-code \
  --function-name $FUNCTION_NAME \
  --zip-file fileb://lambda_package.zip \
  --region $REGION

# Wait for function to be active
echo "⏳ Waiting for Lambda function to be active..."
aws lambda wait function-active-v2 \
  --function-name $FUNCTION_NAME \
  --region $REGION 2>/dev/null || sleep 5

echo "✅ Lambda function updated!"

# Step 3: Get API URL
echo ""
echo "═══════════════════════════════════════════════════"
echo "  🎉 DEPLOYMENT COMPLETE!"
echo "═══════════════════════════════════════════════════"
echo ""

API_URL=$(aws cloudformation describe-stacks \
  --stack-name $STACK_NAME \
  --region $REGION \
  --query "Stacks[0].Outputs[?OutputKey=='ApiUrl'].OutputValue" \
  --output text)

echo "🌐 API URL: $API_URL"
echo ""
echo "📋 Test endpoints:"
echo "  curl $API_URL/api/health"
echo "  curl $API_URL/api/dashboard"
echo "  curl $API_URL/api/users"
echo "  curl \"$API_URL/api/report/trends\""
echo "  curl \"$API_URL/api/report/range?from=2026-05-18&to=2026-06-07\""
echo ""

# Cleanup
rm -f lambda_package.zip
