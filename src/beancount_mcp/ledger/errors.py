from beancount_mcp.models import LedgerError


class LedgerStoreError(Exception):
    """Base class for ledger store failures.

    Every failure has a stable `code` that a program can act on, whatever the wording of the message, and may carry
    `details` that say how to put it right (the candidates of an ambiguous name, the lines that still need an account).
    """

    code = "error"

    def __init__(self, *args, **details):
        super().__init__(*args)
        self.details: dict = details


class InvalidLedgerId(LedgerStoreError):
    code = "invalid_ledger_id"
    pass


class LedgerNotFound(LedgerStoreError):
    code = "ledger_not_found"
    pass


class LedgerExists(LedgerStoreError):
    code = "ledger_exists"
    pass


class UnsupportedStructure(LedgerStoreError):
    code = "unsupported_structure"
    pass


class StaleVersion(LedgerStoreError):
    code = "stale_version"
    pass


class TransactionNotFound(LedgerStoreError):
    code = "not_found"
    pass


class NotEditable(LedgerStoreError):
    code = "not_editable"
    pass


class ChangeRejected(LedgerStoreError):
    """The change would introduce ledger errors, so nothing was written."""
    code = "ledger_rejected"

    def __init__(self, errors: list[LedgerError]):
        super().__init__("; ".join(error.message for error in errors))
        self.errors = errors


class ChangeNotFound(LedgerStoreError):
    code = "not_found"
    pass


class ChangeNotPending(LedgerStoreError):
    code = "proposal_not_pending"
    pass


class ChangeConflict(LedgerStoreError):
    """The target of a pending change was modified after it was proposed."""
    code = "proposal_conflict"


class ApprovalRequired(LedgerStoreError):
    code = "user_only"
    pass


class VersionRequired(LedgerStoreError):
    code = "version_required"
    pass


class RecipeNotFound(LedgerStoreError):
    code = "unsupported_recipe"
    pass


class RecipeError(LedgerStoreError):
    """The recipe cannot be applied with these parameters to this account."""
    code = "invalid_request"


class ImportNotFound(LedgerStoreError):
    code = "not_found"
    pass


class ImportRefused(LedgerStoreError):
    """An uploaded statement cannot be read or used, and why."""
    code = "statement_refused"


class ReceiptRefused(LedgerStoreError):
    """A receipt cannot be stored, found or read, and why."""
    code = "receipt_refused"


class UnsupportedProfile(LedgerStoreError):
    """The profile was written by a newer version of the service."""
    code = "unsupported_profile"


class AmbiguousAccount(RecipeError):
    """A name that fits several accounts."""

    code = "ambiguous_account"


class UnknownAccount(RecipeError):
    """A name that fits no open account."""

    code = "unknown_account"


class MissingSetting(RecipeError):
    """A recipe needs something the account's profile does not say."""

    code = "missing_profile_setting"


class UnresolvedCurrency(RecipeError):
    """An amount needs its currency written, because the account holds several."""

    code = "unresolved_currency"


class IncompleteCategories(RecipeError):
    """Statement lines that still need an account on the other side."""

    code = "import_category_incomplete"
