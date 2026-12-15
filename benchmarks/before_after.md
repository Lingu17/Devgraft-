# devgraft Benchmarks

Three measured side-by-side proofs. Every number below was produced by the commands shown, not
estimated. Token figures use the common 4-bytes-per-token approximation and are marked as approximate.
Created by Lingraj.

## Proof 1: Code Diet

Task given to an agent: return the primary email from a nested API payload.

Before, the default agent output. Divider banner, step comments, a wrapper class around a single
function, and a broad `except Exception` that hides real failures:

```python
# ============================================================
# User Email Extraction Utility
# ============================================================
class UserEmailExtractor:
    """A utility class for extracting user emails from API payloads."""

    def __init__(self, payload):
        self.payload = payload

    def extract(self):
        # Step 1: validate the payload
        if self.payload is None:
            return None
        if not isinstance(self.payload, dict):
            return None
        # Step 2: walk down to the contact block
        try:
            user = self.payload.get("user")
            if user is None:
                return None
            contacts = user.get("contacts")
            if contacts is None:
                return None
        except Exception:
            return None
        # Step 3: find the primary email
        for contact in contacts:
            if contact.get("type") == "email":
                if contact.get("primary") is True:
                    return contact.get("value")
        return None


def get_primary_email(payload):
    extractor = UserEmailExtractor(payload)
    return extractor.extract()
```

After, the same contract under Pillar 8 and Pillar 9:

```python
def primary_email(payload):
    contacts = ((payload if isinstance(payload, dict) else {}).get("user") or {}).get("contacts") or []
    return next((c["value"] for c in contacts if c.get("type") == "email" and c.get("primary")), None)
```

| Metric | Before | After | Change |
| --- | --- | --- | --- |
| Lines | 36 | 3 | 92 percent fewer |
| Bytes | 1179 | 235 | 80 percent fewer |
| Tokens (approx) | 295 | 59 | 80 percent fewer |
| Wrapper classes | 1 | 0 | removed |
| Silent error swallows | 1 | 0 | removed |

Equivalence was checked, not assumed. Both versions were run against 11 inputs (`None`, `{}`, a string,
a list, `user` null, `user` empty, `contacts` null, `contacts` empty, two email contacts with one
primary, a phone-only contact, a single primary email). Differences: 0.

## Proof 2: Zero-AI Fingerprint

Same change, two commit messages. Before:

```text
feat: Implemented Comprehensive Handling For The User Authentication Token Refresh Flow

This commit introduces a complete overhaul of the token refresh mechanism.
It touches the session layer, the HTTP client, and the retry helper in order
to provide improved reliability for end users across all supported platforms.

Changes:
- Updated the token refresh logic
- Added error handling
- Improved code quality
- Updated related files
```

After:

```text
fix: refresh token before the 401 retry, not after
```

Logging from the same patch. Before:

```javascript
console.log("=== STARTING TOKEN REFRESH PROCESS ===");
console.log("Step 1: Checking if the token is expired...");
console.log("Token expiry check completed successfully!");
console.log("=== TOKEN REFRESH PROCESS COMPLETE ===");
```

After:

```javascript
log.debug("token refresh: exp=%s skew=%ss", exp, skew);
```

| Metric | Before | After | Change |
| --- | --- | --- | --- |
| Commit message bytes | 434 | 51 | 88 percent fewer |
| Commit message lines | 11 | 1 | states the actual fix |
| Log statement bytes | 229 | 56 | 76 percent fewer |
| Log lines in hot path | 4 | 1 | 3 removed |
| Divider banners | 2 | 0 | removed |
| Step comments | 1 | 0 | removed |

The before commit says what files moved. The after commit says what behaviour changed, which is the
only part a reviewer or a bisect needs. Emojis, title-case subjects, and the banned word list in
`AGENTS.md` are rejected the same way.

## Proof 3: Local RAG and Token Savings

Question put to an agent against this repository: where is the FTS5 fallback implemented?

Before, the agent reads the indexable source files to find out. After, it runs one query and reads only
the chunks returned.

```bash
python3 scripts/rag.py index .
python3 scripts/rag.py search "fts5 fallback"
```

| Metric | Before (full read) | After (RAG) | Change |
| --- | --- | --- | --- |
| Files opened | 6 | 1 | 5 fewer |
| Bytes into context | 39930 | 5104 | 87.2 percent fewer |
| Tokens into context (approx) | 9982 | 1276 | 87.2 percent fewer |
| Chunks returned | all | 3 | capped at top 3 |
| Index build time | n/a | under 1 second | measured by `tests/verify.py` |
| External dependencies | 0 | 0 | SQLite FTS5 ships with Python |

The first result is `scripts/rag.py:1-35`, the chunk that holds the `CREATE VIRTUAL TABLE` call and the
`sqlite3.OperationalError` branch that falls back to `LIKE`. The saving grows with repository size: the
query cost is fixed at 3 chunks while a full read scales with the tree.

Diff-only editing compounds this. Pillar 5 returns changed lines plus 2 context lines instead of the
rewritten file, so a 3-line fix inside the 85-line `scripts/rag.py` sends roughly 7 lines back instead
of 85, around 92 percent fewer output tokens for the same edit.

## Reproducing

```bash
git clone https://github.com/Lingu17/Devgraft- && cd Devgraft-
python3 tests/verify.py
python3 scripts/rag.py index . && python3 scripts/rag.py search "fts5 fallback" | wc -c
```

Measured on Python 3.13 with SQLite FTS5 available. The byte counts above come from `wc -c`; line counts
from `wc -l`.
