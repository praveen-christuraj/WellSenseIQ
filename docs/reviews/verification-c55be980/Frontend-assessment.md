# Frontend verification · c55be980

**Overall disposition: BLOCKED / NOT RUN for browser acceptance.** Chromium and browser automation are unavailable. `npm ci` exited `EBADENGINE`: installed Node v22.22.3, required >=22.23.4 <23. It did not install dependencies. `node tests/security.mjs` then failed with `ERR_MODULE_NOT_FOUND` for `typescript`. No frontend build, security test, browser journey or API-backed UI role scenario passed in this turn.

All 850 frontend call-site rows in `frontend-call-sites.csv` remain fresh browser `NOT RUN`. Prior UI code findings (verification capability mismatch, missing annual reporting callers/actions, mode gating and history-loading behavior) remain open; see unchanged `docs/reviews/verification-c64d530/frontend.md`. A static read/search does not replace a browser test.
