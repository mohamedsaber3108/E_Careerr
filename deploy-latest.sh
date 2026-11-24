#!/bin/bash
# ============================================================
# Deploy Latest Code to jobs.usamif.com
# Run this ON THE SERVER: bash deploy-latest.sh
# ============================================================

set -e
cd /var/www/usam

echo "=========================================="
echo "🔄 Deploying Latest Code..."
echo "=========================================="

# Initialize git if needed
if [ ! -d .git ]; then
    echo "→ Initializing git repository..."
    git init
    git remote add origin https://github.com/Mahmoud-Elwazeer/E-Career.git
fi

# Fetch and checkout latest
echo "→ Fetching latest code from GitHub..."
git fetch origin develop
git checkout develop
git reset --hard origin/develop

echo "✅ Current commit: $(git log -1 --oneline)"
echo ""

# Update backend
echo "→ Installing Python dependencies..."
source venv/bin/activate
pip install -r backend/requirements/base.txt -q

echo "→ Running database migrations..."
python backend/manage.py migrate --noinput

echo "→ Collecting static files..."
python backend/manage.py collectstatic --noinput --clear

# Build frontend
echo "→ Building React frontend..."
cd frontend
npm ci --prefer-offline --quiet
npm run build

# Restart
echo "→ Restarting services..."
cd ..
sudo systemctl restart usam.service
sleep 3

# Status
echo ""
echo "=========================================="
echo "📊 Service Status:"
echo "=========================================="
sudo systemctl status usam.service --no-pager | head -15

# Test
echo ""
echo "=========================================="
echo "🏥 Health Check:"
echo "=========================================="
HTTP_CODE=$(curl -s -o /dev/null -w "%{http_code}" http://localhost:8000/health/)
if [ "$HTTP_CODE" = "200" ]; then
    echo "✅ Backend: HTTP 200 OK"
else
    echo "❌ Backend: HTTP $HTTP_CODE"
fi

HTTP_CODE=$(curl -s -o /dev/null -w "%{http_code}" https://jobs.usamif.com/)
if [ "$HTTP_CODE" = "200" ]; then
    echo "✅ Frontend: HTTP 200 OK"
else
    echo "❌ Frontend: HTTP $HTTP_CODE"
fi

echo ""
echo "=========================================="
echo "✅ DEPLOYMENT COMPLETE!"
echo "=========================================="
echo "🌐 Site: https://jobs.usamif.com"
echo "📊 Admin: https://jobs.usamif.com/admin/"
echo "=========================================="
