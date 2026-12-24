# Security
Report vulnerabilities privately to the maintainer (Hammad Anwar, MolecuNova) through GitHub "Report a vulnerability", not a public issue.
Deployment notes: set `TBSCREEN_API_KEY` and `TBSCREEN_STAFF_PIN`, serve over HTTPS, store only clinic reference codes (never names or phone numbers), back up `data/*.db`.

## Accounts and tokens (8.0)
Passwords are hashed with scrypt; access tokens last 15 minutes, refresh tokens rotate and a reused refresh token revokes the account's sessions; 5 wrong passwords lock the account for 15 minutes; login and assistant calls have their own, stricter rate limits. On a reachable server set `TBSCREEN_ADMIN_USER` / `TBSCREEN_ADMIN_PASSWORD` before the first start: with no PIN and no user the app is open by design (local use). Assistant questions are cleaned of phone numbers, e-mail addresses, Pakistani CNIC numbers and links before they go to an outside AI service. **Names are not detected.** Cleaning is pattern-based and not a guarantee: never type patient names or other identifiers.

