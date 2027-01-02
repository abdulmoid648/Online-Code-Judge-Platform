# OWASP ZAP baseline scan (PBL 4.2)

The ZAP baseline scan spiders the site and checks every response passively: headers, cookies, forms, and reflected parameters. It sends no attacks.

The latest scan is the [final scan of 2027-01-02](#final-scan-2027-01-02), which also covers signed-in pages. The sections before it describe the first two scans, on 2026-12-28 and 2026-12-29, which were signed out:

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

## Final scan, 2027-01-02

This scan ran on the `final/verify-20-items` branch at 3933362, which has all the open features and the new page design together. `DEBUG` was `False` and the demo data was seeded. ZAP ran three times: signed out, as a student with a test in progress, and as a teacher. For the signed-in runs, ZAP sent the session cookie of a demo account with every request (its `replacer` add-on).

| Run | URLs | FAIL | WARN | PASS | Pages reached |
|---|---|---|---|---|---|
| Signed out | 26 | 0 | 5 | 63 | Sign-in, register, password reset, admin sign-in |
| Student | 53 | 0 | 4 | 64 | Test list, the test in progress, all 6 of its solve pages |
| Teacher | 86 | 0 | 5 | 63 | Dashboard, problem bank, test forms, submissions, results and CSV, leaderboard, analytics, drafts, similarity |

The web log shows that the signed-in pages returned their real content (status 200). The spider also posted the forms it found, without a CSRF token; every one of those requests was refused (403).

| Alert (ZAP id) | Risk | Where | Decision |
|---|---|---|---|
| CSP: style-src unsafe-inline (10055) | Medium | `/admin/login/` only | **Accepted for the Django admin**, as above. No student or teacher page has it. |
| Application error disclosure (90022) | Medium | Teacher, `/submissions/test/1/analytics/` | **False alarm.** ZAP matched the words "internal errors" in the page's own help text ("internal errors left out"). The page returned 200 and shows no error detail. |
| Server leaks version information (10036) | Low | All three runs | **Accepted, deployment note**, as above. |
| User controllable HTML element attribute (10031) | Info | Teacher, the filters on the problem bank and submissions pages | **No action.** The filter form shows the chosen values again, with Django's auto-escaping. |
| Non-storable / storable content (10049), authentication request (10111), session management (10112) | Info | | **No action**, as above. Signed-in pages are sent with `no-store`. |

No fix was needed after this scan: the missing-header alerts from the first scan have not come back.

The new policy was also checked in a browser (headless Chrome) on the same branch. The code editor, the countdown, Run and Submit worked for a student with no policy error in the console.

## Limitations

**All the scans were passive.** ZAP opened pages, read the responses and reported what it saw. It never tried an attack, so "0 FAIL" means that no passive rule failed. It does not mean that the site was tested against attacks.

- **No active scan.** `zap-full-scan.py` was not run, so ZAP tried no SQL injection, cross-site scripting, command injection or path traversal.
- **Forms were not really submitted.** The spider posted forms without a CSRF token and was refused (403), so ZAP never saw the pages that follow a successful form.
- **One test, one student, one teacher.** ZAP does not compare accounts, so it cannot find one user reading another user's data. The automated access tests (`config/tests_access.py`) check that.
- **Admin pages while signed in were not scanned.** ZAP saw only the admin sign-in page.
- **The JSON API was not scanned.** The spider follows links and forms, so it did not call the addresses that the solve page's script uses.
- **The code sandbox is out of its reach.** Malicious submissions are tested separately, against the real runner (`judge/tests_engine.py`).
- **Development server, plain HTTP.** The scans ran on a local copy without HTTPS or a reverse proxy, so they say nothing about a real deployment's TLS or proxy settings.
