---
name: remove-receipt
description: Remove a stored receipt that no entry links to (it goes to the ledger's trash folder)
disable-model-invocation: true
argument-hint: LEDGER PATH
---

```!
node "${CLAUDE_PLUGIN_ROOT}/scripts/review.mjs" unreceipt $ARGUMENTS
```

Report the result above in one or two lines.
