# Design system ("Precision DevTools")

One look for every page: public, student, teacher, administrator, Django admin, error pages and emails.

## How it is put together

| File | What it does |
|---|---|
| `accounts/static/ocj/tokens.css` | The only place colours, fonts and radii are defined, for the light and dark themes. Every page loads it. |
| `accounts/static/ocj/app.css` | Shared parts: top bar, breadcrumbs, cards, tables, badges, alerts, forms, buttons, tabs. |
| `accounts/static/ocj/auth.css`, `admin-login.css` | Sign-in cards and the split administrator sign-in. |
| `accounts/static/ocj/admin.css` | Points Django admin's own variables at the tokens. |
| `assessments/static/assessments/solve.css` | The split solve view and the editor colours. |
| `config/templates/base.html` | The base of every page. `base_auth`, `base_admin_portal` and `base_error` extend it. |
| `config/templates/admin/base_site.html` | The base of every Django admin page. |
| `accounts/templates/partials/` | Pieces to include: `favicon`, `logo`, `brand`, `topbar`, `role_pill`, `icons`, `messages`, `field`, `form_errors`, `verdict`, `difficulty`, `problem_status`, `test_state`, `test_tabs`, `test_crumbs`, `admin_sidebar`. |

## Rules for a new page

1. Extend `base.html` (or `base_auth.html` / `base_admin_portal.html`). The icon, tokens, top bar, theme switch and messages come with it.
2. Use the tokens (`var(--ocj-...)`), never a colour value. For words use a `-text` token: the plain brand colour is not always readable enough.
3. No `style="..."` and no inline event handlers: the Content-Security-Policy blocks them. An inline script needs `nonce="{{ csp_nonce }}"`.
4. Include `partials/verdict.html` for a verdict, so the colour and the words always match. Colour never carries a meaning alone.
5. The burgundy Admin pill is only for administrator pages.
6. An email is `emails/message.html`, filled by `accounts.emails.html_version` from the plain text. Its styles are inline because mail programs ignore stylesheets.

Every visitor starts with the light theme. The sun and moon buttons change it and the browser remembers the choice; the device's own setting is not used.

The theme switch is `admin/color_theme_toggle.html` (it replaces Django's) with `ocj/theme.js`.

Every static address ends in a fingerprint of the file (`config/static_storage.py`), so a browser never shows new pages with an old stylesheet. Always write `{% static %}`, never a plain `/static/` address. Give every `<svg>` a `width` and `height`.

## Which page uses what

| Area | Base | Pages |
|---|---|---|
| Signed out | `base_auth.html` | sign in, register, registration sent, verify email, activate account, password reset (4 pages) |
| Administrator sign-in | `base.html` + `admin-login.css` | `/admin/login/` |
| Student | `base.html` | my tests, test overview, solve view, submission, leaderboard, account |
| Teacher | `base.html` | dashboard, problem bank, problem, problem form, test case form, case import, tests, test form, test, submissions, submission review, results, leaderboard, analytics, drafts, similarity check |
| Administrator | `base_admin_portal.html` | overview, submission queue, platform settings, import students, import result |
| Django admin | `admin/base_site.html` | index, lists, add, change, history, delete, passwords |
| Errors | `base_error.html` | 400, 403, 403 (CSRF), 404, 500 |
| Emails | `emails/message.html` | every email the platform sends |

## What the tests check

- `config/tests_design.py`: every text and background pair meets WCAG AA (4.5:1) in both themes, dark applies only when chosen, every token a stylesheet uses exists, signed-out and Django admin pages carry the design, no form field was left out, and email text is escaped.
- `config/tests_access.py`: every page of every role loads the tokens, icon and logo, and only administrators see the Admin pill.
- `config/tests_favicon.py`: every page template reaches a base that links the icon.

With `DEBUG=True` Django shows its own technical 404 and 500 pages, not these.
