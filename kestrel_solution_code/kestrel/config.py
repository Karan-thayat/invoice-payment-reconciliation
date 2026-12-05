"""Every tunable number and keyword family lives here, so finance can extend the
engine without touching the matching code."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Config:
    # --- payment behaviour (from the brief) ---------------------------------
    early_days: int = 3            # customers pay from 3 days before the due date ...
    late_days: int = 15            # ... to 15 days after it
    loose_early_days: int = 10     # outside the normal window we still look, but
    loose_late_days: int = 45      # only trust the match with supporting evidence
    batch_late_days: int = 35      # older invoices are often swept into a batch
    bank_fee_paise: int = 5000     # a transfer may arrive up to INR 50 short
    gateway_fee: float = 0.025     # gateway settlements arrive up to 2.5% short
    fx_spread: float = 0.005       # the bank keeps up to 0.5% on conversion
    fx_day_slack: int = 1          # rate of the payment date, +/- 1 day
    split_days: int = 30           # two part-payments within 30 days
    batch_max: int = 4             # one line usually pays 2-4 invoices
    batch_pool: int = 16           # cap on invoices considered per subset search
    reversal_days: int = 30        # how far back a return can point

    # --- evidence weights (likelihood-style; 1.0 is "no information") --------
    w_none: float = 1.0            # weight of "this line settles nothing we can see"
    w_ref: float = 40.0            # invoice / PO reference on the line or in a linked advice
    w_ref_partial: float = 12.0    # reference names only part of the group
    w_name: float = 8.0            # payer name identifies exactly one customer
    w_name_ambiguous: float = 3.0  # payer name fits several look-alike customers
    w_remit_customer: float = 6.0  # a linked remittance tells us who paid
    w_conflict: float = 0.02       # the line names somebody else
    w_agree_bonus: float = 1.5     # name and reference agree
    a_exact: float = 15.0          # amount equal to the paisa, uncommon amount
    a_exact_common: float = 6.0    # amount equal, but several invoices share it
    a_fee: float = 5.0             # short by a plausible bank fee
    a_fee_gst: float = 8.0         # ... that is a whole-rupee charge plus 18% GST
    a_fx: float = 4.0              # inside the FX band
    a_gateway: float = 3.0         # inside the (wide) gateway band
    a_explained: float = 12.0      # shortfall explained by the customer, arithmetic checks
    d_in_window: float = 1.0
    d_batch_late: float = 0.6
    d_out_of_window: float = 0.05  # unreferenced late payments are rare (brief)
    d_ref_override: float = 0.9    # a reference excuses a late payment
    s_batch_unreferenced: float = 0.6
    s_batch_anonymous: float = 0.3
    s_split_unreferenced: float = 0.5
    s_split_looks_whole: float = 0.2   # a part that equals some invoice is probably not a part
    s_split_announced: float = 2.0     # the customer said this is a part-payment
    explained_max_short: float = 0.35  # an unquantified deduction may not exceed this share
    habit_bonus: float = 3.0       # payment lag equals this customer's steady habit
    p_cap: float = 0.995           # never claim certainty

    # --- LLM use --------------------------------------------------------------
    llm_model: str = "anthropic/claude-haiku-5.5"
    llm_budget_usd: float = 0.40   # stop asking well before the 0.50 cap
    llm_seconds: float = 150.0     # wall-clock budget for the whole LLM stage
    llm_workers: int = 12
    llm_max_tokens: int = 300
    run_seconds: float = 240.0     # soft deadline for the whole run (limit is 300)

    # --- vocabulary -------------------------------------------------------------
    gateways: tuple = ("RZP", "RAZORPAY", "PAYU", "CCAVENUE", "CCAV", "CASHFREE",
                       "BILLDESK", "INSTAMOJO", "PAYTM", "PHONEPE", "STRIPE", "EASEBUZZ")
    rail_words: tuple = ("NEFT", "RTGS", "IMPS", "UPI", "SWIFT", "ACH", "NACH", "CR", "DR",
                         "BY", "CLG", "CHQ", "CHEQUE", "INWARD", "OUTWARD", "PMT", "PAYMENT",
                         "SETL", "SETTLEMENT", "BILL", "BILLS", "INV", "INVOICE", "REF", "TRF",
                         "TRANSFER", "FROM", "TO", "FT", "INB", "MB", "IB", "PO", "NO", "A", "C",
                         "AC", "THE", "FOR", "AND")
    return_words: tuple = ("RETURN", "RTN", "RETURNED", "REVERSAL", "REVERSED", "REV", "BOUNCE",
                           "BOUNCED", "DISHONOUR", "DISHONOURED", "UNPAID", "REJECT", "REJECTED")
    non_customer_words: tuple = ("INSURANCE", "CLAIM", "REFUND", "INTEREST", "INT", "DIVIDEND",
                                 "SALARY", "PERSONAL", "DEPOSIT", "LOAN", "CASHBACK", "TAX",
                                 "GST", "CBIC", "TDS", "FD", "MATURITY", "SUBSIDY", "CHARGES")
    company_suffixes: tuple = ("PRIVATE", "PVT", "LIMITED", "LTD", "LLP", "LLC", "SAS", "CORP",
                               "CORPORATION", "INC", "GMBH", "CO", "COMPANY", "PLC", "BV", "SA")
    partial_words: str = (r"part\s*\d\s*(?:of|/)\s*\d|part[- ]?payment|partial|instal+ment|"
                          r"balance (?:to follow|will follow|shortly)|final part|first part|"
                          r"second part|tranche|remaining balance")
    deduction_words: str = (r"discount|tds|tax deducted|deduct\w*|credit note|debit note|"
                            r"adjust\w*|withh\w*|rebate|retention|set[- ]?off|net of|\bless\b")
    unusual_words: str = (r"on behalf|behalf of|group compan|sister concern|parent compan|advance|"
                          r"excess|overpa|duplicate|dispute|short[- ]?pa|penalt|interest|"
                          r"round\w* off|write[- ]?off")


DEFAULT = Config()
