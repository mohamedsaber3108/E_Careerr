# Daphne WebSocket service (Rashid chat)

Daphne serves `/ws/rashid/` on 127.0.0.1:8001. Nginx `location /ws/` proxies to it (gunicorn on 8000 stays for HTTP).
Run on the server as a user with sudo. Steps marked **[CHANGES SERVER]** modify it.

Deploy the updated repo files to /var/www/usam first (so `deploy/daphne.service` and `deploy/nginx.conf` are current).

## Install

1. **[CHANGES SERVER]** Copy the unit:
   `sudo cp /var/www/usam/deploy/daphne.service /etc/systemd/system/daphne-usam.service`
2. **[CHANGES SERVER]** `sudo systemctl daemon-reload`
3. **[CHANGES SERVER]** `sudo systemctl enable --now daphne-usam`
4. Check: `systemctl status daphne-usam --no-pager`
5. Check: `journalctl -u daphne-usam -n 50 --no-pager`
6. Check the port: `ss -ltn sport = :8001`
7. Nginx (only needed because `deploy/nginx.conf` changed /ws/ from port 8000 to 8001). Update the live site file to match, then:
   - `sudo nginx -t`
   - **[CHANGES SERVER]** `sudo systemctl reload nginx`
8. Test (expect 101, or 400/403; 404 means nginx or daphne is not wired):
   `curl -s -o /dev/null -w "ws %{http_code}\n" --http1.1 --max-time 5 -H "Connection: Upgrade" -H "Upgrade: websocket" -H "Sec-WebSocket-Version: 13" -H "Sec-WebSocket-Key: $(openssl rand -base64 16)" -H "Origin: https://jobs.usamif.com" https://jobs.usamif.com/ws/rashid/`
   Use `--http1.1`: over HTTP/2 the upgrade is dropped and Django answers 404. Logged out, 403 is the expected answer (the Rashid consumer refuses anonymous users).

## Rollback

1. **[CHANGES SERVER]** `sudo systemctl disable --now daphne-usam`
2. **[CHANGES SERVER]** `sudo rm /etc/systemd/system/daphne-usam.service`
3. **[CHANGES SERVER]** `sudo systemctl daemon-reload`
4. If nginx was edited, restore the previous file, then `sudo nginx -t` and **[CHANGES SERVER]** `sudo systemctl reload nginx`.
