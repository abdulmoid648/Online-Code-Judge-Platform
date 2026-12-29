# OWASP ZAP baseline scan (PBL 4.2)

The ZAP baseline scan spiders the site without signing in and checks every response passively: headers, cookies, forms, and reflected parameters. It sends no attacks. The scan ran twice on 2026-12-28 and 2026-12-29:

- **Before:** `main` at 152e938.
- **After:** the `final/security-headers` branch.

## How it was run

Each scan used its own Compose project, so it touched no other stack or database. The web container ran with `DEBUG=False` and a throwaway `SECRET_KEY`, and the demo data was seeded. ZAP joined the project's network, so no host port was needed.

```sh
docker compose -p ocjp-zap up -d --no-deps db redis runner
docker compose -p ocjp-zap run -d --no-deps --name ocjp-zap-web \
  -e DEBUG=False -e SECRET_KEY=<random> -e ALLOWED_HOSTS=ocjp-zap-web,localhost web
docker exec -e DEMO_ALLOW_SEED=true ocjp-zap-web python manage.py seed --no-samples
docker run --rm --network ocjp-zap_default -v "$PWD:/zap/wrk:rw" ghcr.io/zaproxy/zaproxy:stable \
  zap-baseline.py -t http://ocjp-zap-web:8000/ -r zap-report.html -J zap-report.json -I
```

The reports (`zap-report.html`, `zap-report.json`) are listed in `.gitignore` and are not committed.

## Result

| | URLs | FAIL | WARN | PASS |
|---|---|---|---|---|
| Before (`main`) | 29 | 0 | 8 | 60 |
| After (`final/security-headers`) | 29 | 0 | 6 | 62 |

## Alerts

| Alert (ZAP id) | Risk | Before | After | Decision |
|---|---|---|---|---|
| Content Security Policy header not set (10038) | Medium | `/`, `/accounts/login/`, `/sitemap.xml` | none | **Fixed.** Every response has a policy. Scripts and styles are allowed only from this site or with the request's nonce, and `frame-ancestors 'none'`, `object-src 'none'`, `form-action 'self'` and `base-uri 'self'` are set. |
| CSP: style-src unsafe-inline (10055) | Medium | (no policy, so not checked) | `/admin/` pages only | **Accepted for the Django admin.** Its change list has a `<style>` block without our nonce, and its bundled jQuery writes style attributes. Its scripts are still limited to `'self'` and the nonce. Our own pages allow no inline styles: the two `style="..."` attributes became classes, the two `<style>` blocks carry the nonce, and a test forbids `style=` in our templates. |
| Permissions Policy header not set (10063) | Low | 5 URLs | none | **Fixed.** Camera, microphone, geolocation, payment and USB are off; fullscreen is allowed for this site only (the solve page uses it). |
| Cross-Origin-Resource-Policy missing (90004) | Low | 5 URLs | none | **Fixed.** `same-origin`. |
| Cross-Origin-Embedder-Policy missing (90004) | Low | 5 URLs | none | **Fixed.** `require-corp`, which is safe because every asset is served from this site. |
| Server leaks version information (10036) | Low | 5 URLs | 5 URLs | **Accepted, deployment note.** The header is `WSGIServer/0.2 CPython/3.12.16`, which Django's development server (`runserver`, used by this project's Compose file) sets after Django has returned the response, so the app can't remove it. A production deployment should run a production WSGI server behind a reverse proxy that drops or replaces this header. |
| Non-storable / storable and cacheable content (10049) | Info | | | **No action.** Signed-in pages are sent with `Cache-Control: private, no-store` (tested). The public pages ZAP sees here hold nothing private. |
| Authentication request identified (10111) | Info | | | **No action.** ZAP found the login forms. |
| Session management response identified (10112) | Info | | | **No action.** ZAP found the `csrftoken` cookie. |
| User controllable HTML element attribute (10031) | Info | `/admin/login/?next=` | same | **No action.** Django's admin puts `next` in a hidden input with auto-escaping; ZAP reports the reflection, not an injection. |

## Not covered

- **Signed-in pages.** The baseline scan doesn't sign in, so the solve page, teacher pages and the JSON API weren't spidered. Their headers come from the same middleware and are checked by `config/tests_security_headers.py`, which tests the solve and attempt pages with a signed-in student.
- **Active attacks.** An active scan (`zap-full-scan.py`) wasn't run.
- **Browser behaviour under the new policy** (CodeMirror, the countdown, the confirm dialogs) hasn't been clicked through yet. CodeMirror sets styles through the DOM (`element.style`), which a CSP does not block, but this should be checked in a browser before merging.
