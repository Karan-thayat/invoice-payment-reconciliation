"""Synthetic data generator built from the rules in the brief (not from the dev answers).

Used by the tests and by the timing benchmark. It writes a data folder in the kit's
format and returns the true groups plus the text a scan reader would see.

    python tests/synth.py OUT_DIR [customers] [seed]
"""

import csv
import json
import os
import random
import sys
from datetime import date, timedelta

FIRST = ("Alder Birch Cedar Dune Ember Fjord Garnet Harbor Indigo Juniper Kestrel Lumen Maple Nimbus "
         "Onyx Pinnacle Quartz Raven Sable Tundra Umber Vertex Willow Xenon Yarrow Zephyr Arbor Basalt "
         "Cobalt Delta Echo Flint Granite Helix Ivory Jasper Krypton Lotus Mistral Nova Opal Pewter "
         "Quill Ridge Saffron Topaz Ultra Vista Wren Yonder").split()
SECTOR = "Foods Motors Pharma Textiles Logistics Software Infra Chemicals Packaging Agro Hospitality Electronics".split()
SUFFIX = ["Pvt Ltd", "Private Limited", "LLP", "Ltd", "LLC"]
SERVICE = ["DG set rental", "Pallet hire", "Forklift rental", "IT support", "Cold-chain storage",
           "Labour supply", "Spare parts", "Freight FTL", "Security services", "Warehouse handling charges"]
CITY = "Pune Nagpur Kolkata Vapi Indore Chennai Hosur Bhiwandi Gurugram Surat".split()
REGION = "North South East West Central Prime Global United Royal Metro".split()
PEOPLE = "SNEHA RAO;AMIT SHAH;MARIA DSOUZA;LUKAS MEHTA;NEHA KAPOOR;ROHIT JAIN".split(";")
MON = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
START = date(2027, 1, 4)


def inr(paise):
    """Indian digit grouping: 12345678 paise -> '1,23,456.78'."""
    rupees, p = divmod(paise, 100)
    s = str(rupees)
    head, tail = s[:-3], s[-3:]
    parts = []
    while len(head) > 2:
        parts.insert(0, head[-2:])
        head = head[:-2]
    if head:
        parts.insert(0, head)
    return ",".join(parts + [tail]) + f".{p:02d}"


def generate(out_dir, n_customers=40, seed=7):
    rnd = random.Random(seed)
    data = os.path.join(out_dir, "data")
    os.makedirs(os.path.join(data, "remittances"), exist_ok=True)
    fx, days = {}, 260
    for cur, level in (("USD", 84.0), ("EUR", 91.0)):
        for d in range(days):
            level *= 1 + rnd.uniform(-0.002, 0.002)
            fx[(cur, START + timedelta(days=d))] = round(level, 4)
    customers, invoices, bank, groups, emails, scans = [], [], [], [], [], {}
    names = set()
    while len(customers) < n_customers:
        name = f"{rnd.choice(FIRST)} {rnd.choice(SECTOR)}"
        if n_customers > 300 and rnd.random() < 0.6:
            name = f"{rnd.choice(REGION)} {name}"
        if name in names:
            continue
        names.add(name)
        cid = f"C{len(customers) + 1:04d}"
        roll = rnd.random()
        kind = "gateway" if roll < 0.08 else "fx" if roll < 0.14 else "retainer" if roll < 0.20 else "plain"
        trading = f"{rnd.choice(FIRST)}{rnd.choice(['Kart', 'Hub', 'Direct', 'Loop'])}{len(customers)}"
        notes = {"gateway": f"Customer trades as '{trading}' and settles through a payment gateway; "
                            "gateway charges are borne by Kestrel.",
                 "fx": "Invoices raised in USD; customer remits by SWIFT.",
                 "retainer": "Fortnightly retainer, fixed fee, net 15."}.get(kind, "")
        up = name.upper()
        customers.append(dict(customer_id=cid, legal_name=f"{name} {rnd.choice(SUFFIX)}",
                              known_aliases=up if rnd.random() < 0.7 else "", notes=notes,
                              _kind=kind, _trading=trading, _name=name))
    seq = [1000]

    def new_invoice(c, when, amount, due_days):
        seq[0] += 1
        po = rnd.choice([f"PO-{rnd.randint(1000, 9999)}{seq[0]}", f"45{rnd.randint(10000000, 99999999)}",
                         f"{c['_name'][:3].upper()}/PO/27/{seq[0]}"])
        inv = dict(invoice_id=f"I{seq[0]}", customer_id=c["customer_id"], invoice_no=f"KS/27-28/{seq[0]:04d}",
                   po_number=po, description=f"{rnd.choice(SERVICE)} - {rnd.choice(CITY)} - {MON[when.month - 1]} {when.year}",
                   amount=amount, currency="USD" if c["_kind"] == "fx" else "INR",
                   invoice_date=when, due_date=when + timedelta(days=due_days))
        invoices.append(inv)
        return inv

    def amount():
        if rnd.random() < 0.55:
            return rnd.randint(9, 600) * 59000
        return rnd.randint(500000, 40000000)

    bseq = [0]

    def credit(when, desc, paise):
        bseq[0] += 1
        bank.append(dict(txn_id=f"B{bseq[0]:05d}", date=when, description=desc, amount_inr=paise))
        return bank[-1]["txn_id"]

    def utr():
        return str(rnd.randint(10 ** 11, 10 ** 12 - 1))

    def describe(c, invs, ref, style):
        legal, up = c["legal_name"].upper(), c["_name"].upper()
        tails = " ".join(i["invoice_no"][-4:] for i in invs)
        if style == "a":
            return rnd.choice([f"IMPS-{ref}-{legal[:20]}-{invs[0]['invoice_no']}" if len(invs) == 1 else
                               f"NEFT/{ref}/{legal}/INV {tails}", f"NEFT CR {legal} BILL {tails}",
                               f"RTGS CR-{ref}-{legal}-REF {tails}"])
        if style == "b":
            short = up.replace(" ", "")[:rnd.randint(9, 13)] if rnd.random() < 0.5 else up[:rnd.randint(11, 16)]
            return rnd.choice([f"RTGS {short} {ref[-6:]}", f"NEFT CR {short}", f"IMPS {short} PMT", f"NEFT/{ref}/{short}/"])
        if style == "e" and len(invs) == 1 and invs[0]["po_number"].isdigit():
            return f"IMPS/{ref}/{invs[0]['po_number'][-8:]}"
        return rnd.choice([f"NEFT/{ref}/", f"UPI/{ref}", f"NEFT INWARD {ref}", f"BY CLG {ref[-8:]}"])

    eseq = [0]

    def email(c, when, body, scan_text=None):
        eseq[0] += 1
        rid = f"msg_{eseq[0]:05d}"
        dom = c["_name"].split()[0].lower()
        head = f"From: Asha <asha@{dom}.example>\nDate: {when.isoformat()}\n"
        if scan_text is not None:
            head += f"Attachment: {rid}_advice.jpg\n"
            scans[f"{rid}_advice.jpg"] = scan_text
            with open(os.path.join(data, "remittances", f"{rid}_advice.jpg"), "wb") as f:
                f.write(b"\xff\xd8\xff\xd9")                   # placeholder; the stand-in reader never decodes it
            body = "Kindly refer to the attached advice for details of our payment."
        emails.append((rid, head + "\n" + body + f"\n\nRegards,\nAsha\n{c['legal_name']}\n"))

    def remit(c, invs, paid, when, ref, extra=""):
        how = rnd.random()
        wrong = rnd.random() < 0.06 and len(invs) == 1
        if how < 0.4:
            refs = ", ".join((f"KS/27-28/{int(i['invoice_no'][-4:]) - 1:04d}" if wrong else i["invoice_no"]) for i in invs)
        elif how < 0.7:
            refs = " and ".join(f"inv {int(i['invoice_no'][-4:])}" for i in invs)
        else:
            refs = " and ".join(f"PO {i['po_number']}" for i in invs)
        amt = f"INR {inr(paid)}" if rnd.random() < 0.7 else f"₹{paid / 1e7:.2f} lakh"
        day = rnd.choice([f"{when.day} {MON[when.month - 1]}", when.strftime("%d/%m/%Y"), when.isoformat()])
        text = f"We have paid {refs}. Amount {amt} on {day}." + (f" UTR {ref}." if rnd.random() < 0.5 else "") + extra
        if rnd.random() < 0.15:
            email(c, when, "", scan_text=f"PAYMENT ADVICE\n{c['legal_name']}\n{refs}\nTotal amount paid: {amt}\nValue date: {day}\nUTR: {ref}{extra}")
        else:
            email(c, when + timedelta(days=rnd.randint(0, 2)), text)

    for c in customers:
        kind = c["_kind"]
        if kind == "retainer":
            fee, when = rnd.randint(40, 200) * 59000, START + timedelta(days=rnd.randint(0, 13))
            mine = [new_invoice(c, when + timedelta(days=14 * k), fee, 15) for k in range(rnd.randint(4, 8))]
        else:
            mine = [new_invoice(c, START + timedelta(days=rnd.randint(0, 150)),
                                rnd.randint(50000, 900000) if kind == "fx" else amount(), rnd.choice([15, 30, 45]))
                    for _ in range(rnd.randint(1, 6))]
        mine.sort(key=lambda i: i["due_date"])
        lag_habit, k = rnd.randint(1, 5), 0
        while k < len(mine):
            inv, roll = mine[k], rnd.random()
            size = 1
            if kind == "plain" and roll < 0.12 and k + 1 < len(mine):
                size = min(len(mine) - k, rnd.randint(2, 4))
            invs = [i for i in mine[k:k + size] if (i["due_date"] - inv["due_date"]).days <= 25] or [inv]
            k += len(invs)
            if rnd.random() < 0.15:
                if rnd.random() < 0.3:                                     # a promise that never arrives
                    email(c, inv["due_date"], f"Payment for {inv['invoice_no']} of INR {inr(inv['amount'])} has been processed.")
                continue
            when = max(i["due_date"] for i in invs) + timedelta(days=lag_habit if kind == "retainer" else rnd.randint(-3, 15))
            ref, total, extra = utr(), sum(i["amount"] for i in invs), ""
            style = rnd.choice("aabbdde")
            if kind == "fx":
                paid = int(total * fx[("USD", when)] * (1 - rnd.uniform(0, 0.0045)))
            elif kind == "gateway":
                paid = int(total * (1 - rnd.uniform(0.012, 0.024)))
            else:
                paid = total - (rnd.choice([590, 1180, 2360, 4720]) if rnd.random() < 0.15 else 0)
            need_mail = False
            if kind == "plain" and len(invs) == 1 and rnd.random() < 0.04:  # explained discount
                cut = int(round(total * 0.02))
                paid, need_mail = total - cut, True
                extra = f" We have taken the 2% early-payment discount of Rs.{inr(cut)} (invoice total Rs.{inr(total)})."
                style = rnd.choice("ab")
            if kind == "gateway":
                desc = rnd.choice([f"RZP/{ref}/{c['_trading'].upper()}", f"PAYU*{c['_trading'].upper()}",
                                   f"CASHFREE SETL {c['_trading'].upper()}"])
            else:
                desc = describe(c, invs, ref, style)
            if kind == "plain" and len(invs) == 1 and not need_mail and rnd.random() < 0.04:   # split
                first = int(paid * rnd.uniform(0.3, 0.7))
                b1 = credit(when, describe(c, invs, ref, "a"), first)
                b2 = credit(when + timedelta(days=rnd.randint(3, 20)), describe(c, invs, utr(), rnd.choice("bd")), paid - first)
                groups.append(dict(bank_ids=[b1, b2], invoice_ids=[inv["invoice_id"]], tags=["split"]))
                continue
            bid = credit(when, desc, paid)
            if rnd.random() < 0.04 and kind == "plain":                     # bounce: credit then return
                credit(when + timedelta(days=rnd.randint(1, 6)), f"RETURN NEFT {ref} ACCT CLOSED", -paid)
                remit(c, invs, paid, when, ref)
                continue
            if need_mail or rnd.random() < 0.5:
                remit(c, invs, paid, when, ref, extra)
            tags = ["batch" if len(invs) > 1 else "single", f"desc_{'c' if kind == 'gateway' else style}", kind]
            groups.append(dict(bank_ids=[bid], invoice_ids=[i["invoice_id"] for i in invs], tags=tags))
    paid_ids = {i for g in groups for i in g["invoice_ids"]}
    unpaid = [i for i in invoices if i["invoice_id"] not in paid_ids and i["currency"] == "INR"]
    for _ in range(max(3, len(bank) // 12)):                               # credits that are not customer payments
        when = START + timedelta(days=rnd.randint(10, 180))
        paise = rnd.choice(unpaid)["amount"] if unpaid and rnd.random() < 0.4 else rnd.randint(200000, 20000000)
        credit(when, rnd.choice([f"TRF FROM {rnd.choice(PEOPLE)}", "INSURANCE CLAIM SETTL", "GST REFUND CBIC",
                                 "INT CREDIT SB A/C", f"IMPS {rnd.choice(PEOPLE).split()[0]} {rnd.randint(100000, 999999)} PERSONAL"]), paise)
    for c in rnd.sample(customers, max(1, len(customers) // 8)):           # unrelated mail
        email(c, START + timedelta(days=rnd.randint(0, 150)), "Please note our new billing address. Kindly update your records.")
    rnd.shuffle(bank)

    def write(name, rows, cols):
        with open(os.path.join(data, name), "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(cols)
            for r in rows:
                w.writerow([f"{r[k] / 100:.2f}" if k in ("amount", "amount_inr") else r[k] for k in cols])
    write("customers.csv", customers, ["customer_id", "legal_name", "known_aliases", "notes"])
    write("invoices.csv", invoices, ["invoice_id", "customer_id", "invoice_no", "po_number", "description",
                                     "amount", "currency", "invoice_date", "due_date"])
    write("bank.csv", bank, ["txn_id", "date", "description", "amount_inr"])
    with open(os.path.join(data, "fx_rates.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["date", "currency", "inr_per_unit"])
        for (cur, d), rate in sorted(fx.items(), key=lambda kv: (kv[0][1], kv[0][0])):
            w.writerow([d.isoformat(), cur, rate])
    for rid, text in emails:
        with open(os.path.join(data, "remittances", rid + ".txt"), "w", encoding="utf-8") as f:
            f.write(text)
    answers = {"seed": seed, "groups": groups}
    for name, obj in (("answers.json", answers), ("scan_texts.json", scans)):
        with open(os.path.join(out_dir, name), "w", encoding="utf-8") as f:
            json.dump(obj, f)
    return answers, scans


class ScanReader:
    """Offline stand-in for the LLM client: returns the text behind each synthetic scan
    and counts spend the way the real client does. For tests and timing only."""

    def __init__(self, scans, cost_usd=0.0004, delay=0.0, fail=False):
        self.scans, self.cost, self.delay, self.fail = scans, cost_usd, delay, fail
        self.spent_usd, self.calls = 0.0, 0

    def complete(self, prompt, model=None, max_tokens=512, system=None, json_mode=False,
                 temperature=0.0, images=None):
        import time
        self.calls += 1
        if self.fail:
            raise OSError("network down")
        time.sleep(self.delay)
        self.spent_usd += self.cost
        if images:
            return self.scans.get(os.path.basename(images[0]), "")
        return '{"is_payment": false}'


if __name__ == "__main__":
    out = sys.argv[1]
    a, s = generate(out, int(sys.argv[2]) if len(sys.argv) > 2 else 40, int(sys.argv[3]) if len(sys.argv) > 3 else 7)
    print(f"{len(a['groups'])} true groups, {len(s)} scans -> {out}")
