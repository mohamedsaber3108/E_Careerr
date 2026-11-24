#!/bin/bash
# ============================================================
# Update Existing E-Career Site (jobs.usamif.com)
# Run this on the OLD server: 13.49.49.246
# ============================================================

set -e

echo "=========================================="
echo "🔍 Checking current deployment..."
echo "=========================================="

# Find where the site is deployed
if [ -d "/var/www/usam" ]; then
    PROJECT_DIR="/var/www/usam"
elif [ -d "/home/ubuntu/E-Career" ]; then
    PROJECT_DIR="/home/ubuntu/E-Career"
else
    echo "❌ Cannot find project directory!"
    echo "Please specify the path manually."
    exit 1
fi

echo "✅ Found project at: $PROJECT_DIR"
cd $PROJECT_DIR

echo ""
echo "=========================================="
echo "📦 Current deployment info:"
echo "=========================================="
git remote -v
git branch
echo "Current commit: $(git log -1 --oneline)"
echo ""

# Backup current state
echo "=========================================="
echo "💾 Creating backup..."
echo "=========================================="
BACKUP_DIR="/tmp/usam-backup-$(date +%Y%m%d-%H%M%S)"
mkdir -p $BACKUP_DIR
cp -r backend/.env $BACKUP_DIR/ 2>/dev/null || echo "No .env to backup"
echo "✅ Backup created at: $BACKUP_DIR"
echo ""

# Pull latest code
echo "=========================================="
echo "⬇️  Pulling latest code from GitHub..."
echo "=========================================="
git fetch origin
git stash 2>/dev/null || true
git checkout develop
git pull origin develop
echo "✅ Code updated to: $(git log -1 --oneline)"
echo ""

# Backend updates
echo "=========================================="
echo "🐍 Updating backend..."
echo "=========================================="
cd backend

# Check if venv exists
if [ ! -d "../venv" ]; then
    echo "Creating virtual environment..."
    python3 -m venv ../venv
fi

source ../venv/bin/activate

# Install dependencies
echo "Installing Python packages..."
pip install --upgrade pip -q
pip install -r requirements/base.txt -q
pip install gunicorn -q

# Run migrations
echo "Running database migrations..."
python manage.py migrate --noinput

# Collect static files
echo "Collecting static files..."
python manage.py collectstatic --noinput --clear

cd ..
echo "✅ Backend updated"
echo ""

# Frontend updates
echo "=========================================="
echo "⚛️  Building frontend..."
echo "=========================================="
cd frontend

# Check if node_modules exists
if [ ! -d "node_modules" ]; then
    echo "Installing npm packages..."
    npm install
else
    echo "Updating npm packages..."
    npm ci --prefer-offline
fi

# Build production bundle
echo "Building React app..."
npm run build

echo "✅ Frontend built successfully"
cd ..
echo ""

# Restart services
echo "=========================================="
echo "🔄 Restarting services..."
echo "=========================================="

# Find gunicorn service name
GUNICORN_SERVICE=$(sudo systemctl list-units --type=service --all | grep gunicorn | awk '{print $1}' | head -1)

if [ -n "$GUNICORN_SERVICE" ]; then
    echo "Restarting $GUNICORN_SERVICE..."
    sudo systemctl restart $GUNICORN_SERVICE
    sleep 3

    if sudo systemctl is-active --quiet $GUNICORN_SERVICE; then
        echo "✅ Gunicorn restarted successfully"
    else
        echo "❌ Gunicorn failed to start!"
        sudo journalctl -u $GUNICORN_SERVICE -n 20 --no-pager
        exit 1
    fi
else
    echo "⚠️  No gunicorn service found - you may need to start it manually"
fi

# Reload Nginx
echo "Reloading Nginx..."
sudo nginx -t && sudo systemctl reload nginx
echo "✅ Nginx reloaded"
echo ""

# Health check
echo "=========================================="
echo "🏥 Running health checks..."
echo "=========================================="

# Check backend
echo -n "Backend API: "
HTTP_CODE=$(curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1:8000/health/ 2>/dev/null || echo "000")
if [ "$HTTP_CODE" = "200" ]; then
    echo "✅ Working (HTTP 200)"
else
    echo "❌ Failed (HTTP $HTTP_CODE)"
fi

# Check frontend
echo -n "Frontend: "
HTTP_CODE=$(curl -s -o /dev/null -w "%{http_code}" http://localhost/ 2>/dev/null || echo "000")
if [ "$HTTP_CODE" = "200" ]; then
    echo "✅ Working (HTTP 200)"
else
    echo "❌ Failed (HTTP $HTTP_CODE)"
fi

# Check public URL
echo -n "Public URL: "
HTTP_CODE=$(curl -s -o /dev/null -w "%{http_code}" https://jobs.usamif.com/health/ 2>/dev/null || echo "000")
if [ "$HTTP_CODE" = "200" ]; then
    echo "✅ Working (HTTP 200)"
else
    echo "⚠️  Failed (HTTP $HTTP_CODE) - may need SSL/DNS fix"
fi

echo ""
echo "=========================================="
echo "✅ DEPLOYMENT COMPLETE!"
echo "=========================================="
echo "🌐 Site: https://jobs.usamif.com"
echo "📊 Admin: https://jobs.usamif.com/admin/"
echo "🔍 Logs: sudo journalctl -u $GUNICORN_SERVICE -f"
echo ""
echo "Updated to commit: $(git log -1 --oneline)"
echo "=========================================="
