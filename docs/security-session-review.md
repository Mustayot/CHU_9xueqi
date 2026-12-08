# Security review: session and account isolation

## Scope and baseline

- Upstream: [Yucheng0317/CHU_9xueqi](https://github.com/Yucheng0317/CHU_9xueqi), main, base commit `d1ae2f77c93523dc11a5bad1712446b9234fc7b2`.
- Original main.html Git blob: `88a2757f22529bbfa7d725c05c84d6046710ba69`. The fork and upstream had identical source bytes at verification.
- The local baseline was reconstructed from the exact upstream HTML because direct cloning was unavailable. The remote commit uses the actual upstream tree and history.
- Reference: [RealWorld AGENTS.md](https://github.com/Mustayot/RealWorld/blob/main/AGENTS.md), [contribution guidelines](https://github.com/Mustayot/RealWorld/blob/main/CONTRIBUTING.md), [documentation policy](https://github.com/Mustayot/RealWorld/blob/main/docs/development/documentation-style.md), [testing requirements](https://github.com/Mustayot/RealWorld/blob/main/docs/development/build-and-test.md), and [coding style](https://github.com/Mustayot/RealWorld/blob/main/docs/development/coding-style.md). Applied principles: fail closed, verified identity, fenced asynchronous work, scoped changes, negative regression tests, truthful evidence, and Conventional Commits. Rust-specific infrastructure is not applicable.

## Findings and remediation

| Finding | Root cause | Remediation |
| --- | --- | --- |
| Credential persistence | The previous remember-login behavior retained passwords in browser storage. | Remove legacy credentials and persistent tokens; remember only an opted-in account name. |
| Session termination | Logout did not consistently invalidate pending operations or remove sensitive session state. | Centralize session teardown, cancel outstanding requests, and fence asynchronous work by session generation. |
| Account isolation | Cache restoration and personal preferences were not consistently bound to authenticated identity. | Establish identity before restoring data; namespace caches, favorites, calendars and seen IDs; reject unbound legacy data. |

## Compatibility

- The single-file HTML architecture, password login, pasted-token login, filtering, activity refresh and same-account cache restoration remain supported. No runtime dependencies or build framework are added.
- Remember-password becomes opt-in remember-account. A valid session token can resume after identity verification on reload. Expired sessions require manual login.
- Unauthenticated sessions cannot display private cache previews. Legacy caches, favorites and calendars without trustworthy ownership are discarded. Users may need to recreate favorites and reimport calendars.
- Imported activity JSON is not an authenticated record of registration or favorites. Those flags are ignored on import, and existing current-account registration state is preserved.
- The change does not alter upstream API contracts or unrelated functionality.

## Verification

Environment: Debian 13, Python 3.13.5, Playwright 1.57.0, Chromium 144.0.7559.96, Node.js 22.16.0.

```sh
python -m pip install playwright==1.57.0
# Install Chromium separately and set CHROMIUM to its executable if necessary.
python tests/security_regression.py
```

The [regression suite](../tests/security_regression.py) loads the actual HTML into Chromium, replaces Web Storage with isolated in-memory stores, and mocks authentication and activity responses. Delayed responses intentionally ignore cancellation to test the generation fence. All outgoing network routes are aborted. Reload tests reconstruct a document from the mocked storage snapshot rather than exercising native storage persistence.

| Regression case | Result |
| --- | --- |
| Legacy cleanup and reconstructed reload | Pass |
| Explicit logout and reauthentication prevention | Pass |
| Ordinary expiration | Pass |
| Account switching and same-account restoration | Pass |
| Stale detail and announcement responses | Pass |
| Stale identity responses | Pass |
| Pasted-token login and cache ownership | Pass |
| Missing authenticated identity | Pass |
| Delayed JSON import and unbound registration/favorite flags | Pass |
| Delayed calendar import | Pass |

Local final run: 10 passed, 0 failed, 6.225 seconds, exit 0. Both inline JavaScript scripts passed `node --check`; `git diff --check` passed. Three targeted negative regressions against the unchanged source failed as expected. The full application diff was reviewed and the local patch applied successfully to an independent reconstructed baseline. These are local verification results, not GitHub CI results.

## Limitations

- Application-level account isolation is not an operating-system or browser-origin security boundary. Persistent caches are not encrypted; separate browser profiles are appropriate for local confidentiality.
- Local logout does not establish server-side token revocation or cross-tab logout. Other authenticated tabs may retain independent sessions.
- Legacy cleanup is best effort if storage access is denied. Deletion cannot guarantee erasure from backups, other origins, or previously exported files. Previously stored passwords may warrant rotation.
- Native origin navigation was blocked by the execution environment. Native file URL behavior, browser storage persistence and live API compatibility remain unverified.
- No real student credentials were used and no university requests were sent. No merge is authorized.
