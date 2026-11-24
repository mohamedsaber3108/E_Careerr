#!/bin/bash
# Fix permissions for Gunicorn

echo "Creating logs directories..."
sudo mkdir -p /var/www/usam/backend/logs
sudo mkdir -p /var/www/usam/logs

echo "Fixing ownership..."
sudo chown -R www-usam:www-data /var/www/usam/

echo "Setting directory permissions..."
sudo chmod -R 755 /var/www/usam/
sudo chmod -R 775 /var/www/usam/logs/
sudo chmod -R 775 /var/www/usam/backend/logs/

echo "Fixing www-usam home directory..."
sudo mkdir -p /home/www-usam
sudo chown www-usam:www-data /home/www-usam
sudo chmod 755 /home/www-usam

echo "Restarting Gunicorn..."
sudo systemctl restart gunicorn-usam

sleep 3

echo ""
echo "=== Service Status ==="
sudo systemctl status gunicorn-usam --no-pager

echo ""
echo "=== Testing backend ==="
curl -I http://127.0.0.1:8000/health/ || echo "Backend not responding"
