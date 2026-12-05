"""Plain data records shared by every stage."""

from dataclasses import dataclass, field
from datetime import date


@dataclass
class Customer:
    id: str
    legal_name: str
    aliases: list
    notes: str
    keys: set = field(default_factory=set)       # compact name forms a bank line may show
    trading: set = field(default_factory=set)    # compact trading names ("trades as ...")
    core: str = ""                               # legal name without company suffixes


@dataclass
class Invoice:
    id: str
    customer_id: str
    invoice_no: str
    po: str
    description: str
    amount: int                 # paise, in the invoice currency
    currency: str
    invoice_date: date
    due_date: date
    tail: int = -1              # numeric tail of the invoice number (416 for .../0416)


@dataclass
class BankLine:
    id: str
    date: date
    description: str
    amount: int                                  # paise; credits positive
    gateway: bool = False
    name_text: str = ""                          # what is left after rails, refs and keywords
    customers: frozenset = frozenset()           # customers the name could be
    unknown_payer: bool = False                  # a name is shown and it is nobody we invoice
    ref_invoices: frozenset = frozenset()        # invoices referenced on the line itself
    ref_numbers: tuple = ()                      # digit runs usable as UTR / return references
    excluded: str = ""                           # reason this line must not settle anything


@dataclass
class Remittance:
    """What a customer told us about a payment, after Python has checked it."""
    id: str
    source: str                                  # "email", "scan" or "llm"
    senders: frozenset = frozenset()
    sent: date = None
    pay_dates: tuple = ()
    amounts: tuple = ()                          # Money
    utrs: tuple = ()
    invoices: frozenset = frozenset()            # references that belong to the sender
    foreign_refs: int = 0                        # references that point at someone else's invoice
    partial: bool = False
    deduction_note: bool = False
    percents: tuple = ()
    payment_like: bool = False
    text: str = ""


@dataclass
class Link:
    """A remittance tied to one bank line, and how firmly."""
    remittance: Remittance
    strength: float                              # 1.0 = shared UTR; lower for amount/date only
    how: str = ""


@dataclass
class Candidate:
    bank_ids: tuple
    invoice_ids: tuple
    weight: float
    reasons: list = field(default_factory=list)
    p: float = 0.0
    lag: int = None                              # days after due date (single-invoice groups)

    @property
    def key(self):
        return (frozenset(self.bank_ids), frozenset(self.invoice_ids))
