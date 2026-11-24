#!/bin/bash
# Fix unfold import_export imports

cd /var/www/usam

echo "=== Finding unfold.contrib.import_export imports ==="
grep -r "unfold.contrib.import_export" backend/apps/

echo ""
echo "=== Replacing with standard import_export ==="
find backend/apps -name "admin.py" -exec sed -i 's|from unfold.contrib.import_export.admin import ImportExportModelAdmin|from import_export.admin import ImportExportModelAdmin|g' {} \;
find backend/apps -name "admin.py" -exec sed -i 's|from unfold.contrib.import_export.admin import|from import_export.admin import|g' {} \;

echo ""
echo "=== Adding import_export to INSTALLED_APPS ==="
grep -n "import_export" backend/config/settings/base.py || sed -i '/"unfold.contrib.import_export",/a\    "import_export",' backend/config/settings/base.py

echo ""
echo "=== Verifying changes ==="
grep -r "ImportExportModelAdmin" backend/apps/ | head -5

echo ""
echo "=== Testing Django startup ==="
source venv/bin/activate
cd backend
python manage.py check --deploy

echo ""
echo "=== Running migrations ==="
python manage.py migrate --noinput

echo ""
echo "=== Collecting static files ==="
python manage.py collectstatic --noinput --clear

echo ""
echo "=== Restarting service ==="
cd ..
sudo systemctl restart usam.service
sleep 5
sudo systemctl status usam.service --no-pager | head -20

echo ""
echo "=== Testing scraper commands ==="
cd backend
python manage.py help | grep -E "(scrape|expire|import_companies|verify_apply)"

echo ""
echo "=== Testing site ==="
curl -I https://jobs.usamif.com/health/
