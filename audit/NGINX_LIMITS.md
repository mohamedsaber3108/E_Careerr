# nginx limits for the API (text for the deploy block)

Django cannot refuse an oversized upload before it has read the body. Put the cap in nginx, in the `server` block
(or the `location /api/` block) that proxies to the backend:

```
client_max_body_size 10m;
```

This matches `MAX_UPLOAD_SIZE` (10 MB by default, `MAX_UPLOAD_SIZE_MB`). nginx answers 413 for anything larger, so the
body is never forwarded. If `MAX_UPLOAD_SIZE_MB` is raised, raise this line with it.

Pass exactly one client address to Django. Production settings set `REST_FRAMEWORK["NUM_PROXIES"] = 1`, which
takes the last address in `X-Forwarded-For`, so nginx must append the real client and keep what the client sent
before it:

```
proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
proxy_set_header X-Forwarded-Proto $scheme;
```

If another proxy or CDN sits in front of nginx, `NUM_PROXIES` must be 2.

Check after deploy: `nginx -t`, reload, then confirm a request with a forged `X-Forwarded-For: 1.2.3.4` still
hits the login limit (11th attempt in a minute returns 429).
