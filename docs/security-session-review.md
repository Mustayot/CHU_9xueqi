# Security review: session and account isolation

## Scope and baseline

- Upstream: [Yucheng0317/CHU_9xueqi](https://github.com/Yucheng0317/CHU_9xueqi), main, base commit `d1ae2f77c93523dc11a5bad1712446b9234fc7b2`.
- Original main.html Git blob: `88a2757f22529bbfa7d725c05c84d6046710ba69`. The fork and upstream had identical source bytes at initial verification.
- Reference: [RealWorld AGENTS.md](https://github.com/Mustayot/RealWorld/blob/main/AGENTS.md), [contribution guidelines](https://github.com/Mustayot/RealWorld/blob/main/CONTRIBUTING.md), [documentation policy](https://github.com/Mustayot/RealWorld/blob/main/docs/development/documentation-style.md), and [testing requirements](https://github.com/Mustayot/RealWorld/blob/main/docs/development/build-and-test.md). Apply fail-closed behavior, verified identity, scoped changes, negative regressions, reproducible evidence, and Conventional Commits. Rust-specific infrastructure is not applicable.
- The maintainer of the fork requested preservation of remember-password, automatic login, and automatic reauthentication. The credential-persistence remediation is withdrawn as a compatibility exception; the other two fixes remain in scope.

## Findings and disposition

| Finding | Root cause | Disposition |
| --- | --- | --- |
| Credential persistence | Remember-login retains a reusable plaintext password in browser storage. | **Unresolved by design.** Preserve opt-in password storage and automatic authentication, with an explicit risk warning and default-off selection for new users. |
| Session termination | Logout did not consistently invalidate pending operations or prevent unintended reauthentication. | Centralize teardown, cancel requests, fence asynchronous work, and remove remembered credentials on explicit logout. |
| Account isolation | Cache restoration and personal preferences were not consistently bound to authenticated identity. | Verify identity before restoring private data; namespace caches, favorites, calendars, and seen IDs; reject unbound legacy private data. |

## Authentication and compatibility

- Preserve password login, pasted-token login, remember-password, automatic login on startup, and automatic reauthentication after ordinary expiry. No runtime dependency or build framework is introduced.
- Persist credentials only when the user selects remember-password and authentication establishes an account identity. Valid legacy remembered passwords are retained for compatibility; malformed entries and unbound legacy private caches are discarded.
- A valid stored session token takes precedence at startup. An expired token can recover using credentials bound to its verified account. An unbound legacy token cannot establish that correspondence; manual login may be required in this case.
- Expiry allows one automatic recovery attempt for the current account. A mismatched account, failed authentication, or an immediately expired replacement token requires manual login. Stale completions cannot restore a logged-out session.
- Explicit logout removes stored credentials and tokens, clears account state, and prevents automatic recovery in the current session. Unticking remember-password removes stored credentials. A new explicit password or token login discards the previously remembered credentials.
- Existing filtering, activity refresh, and same-account cache restoration remain supported. Old unbound favorites and calendars cannot safely be migrated and may need to be recreated or reimported.
- Imported activity JSON is not an authenticated record of registration or favorites. Ignore those flags on import and preserve existing current-account registration state.

## Verification

Environment: Debian 13, Python 3.13.5, Playwright 1.57.0, Chromium 144.0.7559.96, Node.js 22.16.0.

```sh
python -m pip install playwright==1.57.0
# Install Chromium separately and set CHROMIUM to its executable if necessary.
python tests/security_regression.py
```

The [regression suite](../tests/security_regression.py) loads the actual HTML in Chromium, replaces Web Storage with isolated in-memory stores, mocks authentication and activity responses, and aborts all outgoing network routes. Delayed responses intentionally ignore cancellation to test the generation fence. Reloads reconstruct a document from the mocked storage snapshot.

| Regression coverage | Result |
| --- | --- |
| Legacy credential preservation and unbound cache cleanup, valid token reload | Pass |
| Remembered-password login on a fresh tab, opt-out | Pass |
| Expiry recovery, expiry without credentials, bounded failed recovery | Pass |
| Expired token on reload: same-account recovery and rejection of foreign credentials | Pass |
| Explicit logout, logout during pending reauthentication | Pass |
| Account switching, same-account restoration, foreign recovery rejection | Pass |
| Stale detail, announcement, and identity responses | Pass |
| Token login, mismatched cache ownership, missing identity | Pass |
| Delayed JSON and calendar imports; unbound registration and favorite flags | Pass |

Local final run: 18 passed, 0 failed, 9.650 seconds, exit 0. Both inline JavaScript scripts passed `node --check`; `git diff --check` passed. The compatibility diff was reviewed. These are local results, not GitHub CI results.

## Remaining security risks and limitations

- A remembered password is plaintext in localStorage. Origin scripts, local browser-profile access, or other local compromise may expose it. This is an explicit compatibility exception, not a secure credential vault or a fix for the original persistence vulnerability. Use only on a trusted private device; a future solution should use a supported secure credential mechanism or server-issued refresh token.
- Application account isolation does not provide browser-origin or operating-system isolation. Persistent account caches are not encrypted.
- Local logout does not prove server-side token revocation or cross-tab logout. Other authenticated tabs may retain independent sessions. Storage cleanup is best effort if access is denied; it cannot erase backups, other origins, or previously exported files.
- Native origin navigation was blocked by the execution environment. Native file URL behavior, browser storage persistence, and live API compatibility remain unverified.
- No real student credentials were used, and no university requests were sent. No merge is authorized.
