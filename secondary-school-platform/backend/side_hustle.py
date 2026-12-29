"""Think Tank Side Hustle: 10% of a friend's first verified payment.

Earn even if not currently subscribed. 7-day hold, 21 days if fraud-flagged.
Payout minimum ₦2,000, maximum ₦50,000 per request. REFINERY approves,
marks paid, freezes/unfreezes. Manual refunds outside Paystack do not
auto-reverse: check flags before paying.
"""
import re, secrets
RATE_PERCENT=10; HOLD_DAYS=7; FRAUD_HOLD_DAYS=21
MIN_PAYOUT_KOBO=200_000; MAX_PAYOUT_KOBO=5_000_000
ANNOUNCE=("Side Hustle: earn 10% of a friend's first verified payment. "
 "You earn even if you are not currently subscribed. Share your link, "
 "your friend joins and pays, money enters your wallet after the hold.")

class SideHustleError(Exception):
    def __init__(self,code,message,status=400):
        super().__init__(message); self.code=code; self.status=status

def commission_kobo(amount_kobo):
    if isinstance(amount_kobo,bool) or not isinstance(amount_kobo,int) or amount_kobo<=0:
        raise SideHustleError("invalid_amount","Payment amount is not valid.")
    return amount_kobo*RATE_PERCENT//100

def hold_days(flags): return FRAUD_HOLD_DAYS if flags else HOLD_DAYS

def fraud_flags(referrer, referred, recent_count=0, circular=False):
    """referrer/referred: dicts with email; pure, testable."""
    flags=[]
    if referrer.get("id")==referred.get("id"): flags.append("self_referral")
    if (referrer.get("email") or "").lower()==(referred.get("email") or "").lower() and referred.get("email"):
        flags.append("same_email")
    if circular: flags.append("circular_referral")
    if recent_count>=5: flags.append("rapid_referrals_5_in_24h")
    return flags

def validate_payout(amount_kobo, available_kobo, frozen=False):
    if frozen: raise SideHustleError("wallet_frozen","Your wallet is frozen. Contact Think Tank support.",403)
    if amount_kobo<MIN_PAYOUT_KOBO:
        raise SideHustleError("below_minimum","Minimum payout is ₦2,000.")
    if amount_kobo>MAX_PAYOUT_KOBO:
        raise SideHustleError("above_cap","Maximum payout per request is ₦50,000.")
    if amount_kobo>available_kobo:
        raise SideHustleError("insufficient_balance","That is more than your available wallet balance.")
    return True

def _conn():
    from database import connection; return connection()

def ensure_code(conn, student_id):
    row=conn.execute("SELECT code FROM referral_codes WHERE student_id=%s",(student_id,)).fetchone()
    if row: return row["code"]
    for _ in range(20):
        code="TT"+"".join(secrets.choice("ABCDEFGHJKMNPQRSTUVWXYZ23456789") for _ in range(7))
        r=conn.execute("INSERT INTO referral_codes(student_id,code) VALUES(%s,%s) ON CONFLICT DO NOTHING RETURNING code",(student_id,code)).fetchone()
        if r: return r["code"]
        row=conn.execute("SELECT code FROM referral_codes WHERE student_id=%s",(student_id,)).fetchone()
        if row: return row["code"]
    raise SideHustleError("code_unavailable","Could not create your Side Hustle code. Try again.",503)

def attribute(conn, referred_id, code, referred_email=None):
    """Record who invited a new student. Best-effort, never blocks signup."""
    code=re.sub(r"[^A-Z0-9]","",str(code or "").upper())[:12]
    if not code: return None
    ref=conn.execute("SELECT c.student_id,s.email FROM referral_codes c JOIN students s ON s.id=c.student_id WHERE c.code=%s",(code,)).fetchone()
    if not ref or str(ref["student_id"])==str(referred_id): return None
    recent=conn.execute("SELECT count(*) n FROM referral_attributions WHERE referrer_student_id=%s AND created_at>now()-interval '24 hours'",(ref["student_id"],)).fetchone()["n"]
    circular=bool(conn.execute("SELECT 1 FROM referral_attributions WHERE referred_student_id=%s AND referrer_student_id=%s",(ref["student_id"],referred_id)).fetchone())
    flags=fraud_flags({"id":str(ref["student_id"]),"email":ref["email"]},{"id":str(referred_id),"email":referred_email},recent,circular)
    conn.execute("INSERT INTO referral_attributions(referred_student_id,referrer_student_id,code,fraud_flags) VALUES(%s,%s,%s,%s) ON CONFLICT DO NOTHING",(referred_id,ref["student_id"],code,flags))
    return {"referrer_student_id":str(ref["student_id"]),"fraud_flags":flags}

def credit_first_payment(conn, payment_id, student_id, amount_kobo):
    """Inside fulfilment transaction. Only first verified payment earns."""
    prior=conn.execute("SELECT count(*) n FROM payment_transactions WHERE student_id=%s AND status='successful' AND id<>%s",(student_id,payment_id)).fetchone()["n"]
    if prior: return None
    a=conn.execute("SELECT referrer_student_id,fraud_flags FROM referral_attributions WHERE referred_student_id=%s",(student_id,)).fetchone()
    if not a: return None
    flags=list(a["fraud_flags"] or [])
    amt=commission_kobo(amount_kobo)
    if amt<=0: return None
    row=conn.execute("""INSERT INTO referral_earnings(referrer_student_id,referred_student_id,payment_id,payment_amount_kobo,amount_kobo,fraud_flags,available_at)
      VALUES(%s,%s,%s,%s,%s,%s,now()+make_interval(days=>%s)) ON CONFLICT DO NOTHING RETURNING id""",
      (a["referrer_student_id"],student_id,payment_id,amount_kobo,amt,flags,hold_days(flags))).fetchone()
    if row:
        conn.execute("INSERT INTO referral_wallets(student_id) VALUES(%s) ON CONFLICT DO NOTHING",(a["referrer_student_id"],))
        conn.execute("INSERT INTO referral_audit(student_id,action,detail) VALUES(%s,'earning_credited',%s)",(a["referrer_student_id"],f"{amt} kobo, hold {hold_days(flags)} days, flags {flags}"))
    return {"amount_kobo":amt,"hold_days":hold_days(flags),"fraud_flags":flags} if row else None

def wallet(student_id):
    with _conn() as conn:
        code=ensure_code(conn,student_id)
        conn.execute("INSERT INTO referral_wallets(student_id) VALUES(%s) ON CONFLICT DO NOTHING",(student_id,))
        # Release matured holds.
        conn.execute("UPDATE referral_earnings SET status='available' WHERE referrer_student_id=%s AND status='held' AND available_at<=now()",(student_id,))
        w=conn.execute("SELECT frozen_at,freeze_reason,bank_name,account_number,account_name FROM referral_wallets WHERE student_id=%s",(student_id,)).fetchone()
        sums={r["status"]:int(r["total"]) for r in conn.execute("SELECT status,COALESCE(sum(amount_kobo),0) total FROM referral_earnings WHERE referrer_student_id=%s GROUP BY status",(student_id,)).fetchall()}
        friends=conn.execute("SELECT count(*) n FROM referral_attributions WHERE referrer_student_id=%s",(student_id,)).fetchone()["n"]
        payouts=[dict(r) for r in conn.execute("SELECT id::text,amount_kobo,status,requested_at,paid_at FROM referral_payouts WHERE student_id=%s ORDER BY requested_at DESC LIMIT 20",(student_id,)).fetchall()]
    pending=sum(int(x["amount_kobo"]) for x in payouts if x["status"] in ("requested","approved"))
    avail=max(0,sums.get("available",0)-pending)
    return {"code":code,"share_path":f"/?ref={code}","announce":ANNOUNCE,
      "friends_joined":int(friends),"held_kobo":sums.get("held",0),
      "available_kobo":avail,"requested_kobo":pending,
      "paid_kobo":sums.get("paid",0),"frozen":bool(w and w["frozen_at"]),
      "freeze_reason":(w or {}).get("freeze_reason"),
      "bank":{"bank_name":(w or {}).get("bank_name"),"account_number":(w or {}).get("account_number"),"account_name":(w or {}).get("account_name")},
      "min_payout_kobo":MIN_PAYOUT_KOBO,"max_payout_kobo":MAX_PAYOUT_KOBO,
      "can_request":avail>=MIN_PAYOUT_KOBO and not (w and w["frozen_at"]),
      "payouts":[{**p,"requested_at":str(p["requested_at"]),"paid_at":str(p["paid_at"]) if p["paid_at"] else None} for p in payouts]}

def save_bank(student_id,data):
    bank=str(data.get("bank_name") or "").strip()[:80]
    acct=re.sub(r"\D","",str(data.get("account_number") or ""))
    name=str(data.get("account_name") or "").strip()[:120]
    if not bank or not (10<=len(acct)<=11) or len(name)<3:
        raise SideHustleError("bank_details","Enter bank name, 10-digit account number and account name.")
    with _conn() as conn:
        conn.execute("INSERT INTO referral_wallets(student_id,bank_name,account_number,account_name) VALUES(%s,%s,%s,%s) ON CONFLICT(student_id) DO UPDATE SET bank_name=EXCLUDED.bank_name,account_number=EXCLUDED.account_number,account_name=EXCLUDED.account_name,updated_at=now()",(student_id,bank,acct,name))
        # Duplicate bank warning flag for admin (not shown as accusation).
        dup=conn.execute("SELECT count(*) n FROM referral_wallets WHERE account_number=%s AND student_id<>%s",(acct,student_id)).fetchone()["n"]
        if dup: conn.execute("INSERT INTO referral_audit(student_id,action,detail) VALUES(%s,'duplicate_bank_warning',%s)",(student_id,f"bank account also on {dup} wallet(s)"))
    return wallet(student_id)

def request_payout(student_id, amount_kobo=None):
    with _conn() as conn:
        conn.execute("SELECT student_id FROM referral_wallets WHERE student_id=%s FOR UPDATE",(student_id,)).fetchone()
        conn.execute("UPDATE referral_earnings SET status='available' WHERE referrer_student_id=%s AND status='held' AND available_at<=now()",(student_id,))
        w=conn.execute("SELECT * FROM referral_wallets WHERE student_id=%s",(student_id,)).fetchone()
        if not w or not w["account_number"]:
            raise SideHustleError("bank_details","Save your bank details first, then request payout.")
        avail=int(conn.execute("SELECT COALESCE(sum(amount_kobo),0) t FROM referral_earnings WHERE referrer_student_id=%s AND status='available'",(student_id,)).fetchone()["t"]) - int(conn.execute("SELECT COALESCE(sum(amount_kobo),0) t FROM referral_payouts WHERE student_id=%s AND status IN ('requested','approved')",(student_id,)).fetchone()["t"])
        amt=int(amount_kobo) if amount_kobo else min(avail,MAX_PAYOUT_KOBO)
        validate_payout(amt,avail,bool(w["frozen_at"]))
        p=conn.execute("INSERT INTO referral_payouts(student_id,amount_kobo,bank_name,account_number,account_name) VALUES(%s,%s,%s,%s,%s) RETURNING id::text",(student_id,amt,w["bank_name"],w["account_number"],w["account_name"])).fetchone()
        conn.execute("INSERT INTO referral_audit(student_id,action,detail) VALUES(%s,'payout_requested',%s)",(student_id,f"{amt} kobo payout {p['id']}"))
    return {"payout_id":p["id"],"amount_kobo":amt,"status":"requested",
            "message":"Payout requested. Emmanuel will check flags, approve and pay."}

def admin_dashboard():
    with _conn() as conn:
        payouts=[dict(r) for r in conn.execute("""SELECT p.id::text,p.student_id::text,p.amount_kobo,p.status,p.bank_name,p.account_number,p.account_name,p.requested_at,s.display_name,s.email
          FROM referral_payouts p JOIN students s ON s.id=p.student_id ORDER BY (p.status='requested') DESC,p.requested_at DESC LIMIT 100""").fetchall()]
        flagged=[dict(r) for r in conn.execute("""SELECT e.id::text,e.amount_kobo,e.fraud_flags,e.status,s.display_name,s.email FROM referral_earnings e JOIN students s ON s.id=e.referrer_student_id WHERE cardinality(e.fraud_flags)>0 ORDER BY e.created_at DESC LIMIT 50""").fetchall()]
        wallets=[dict(r) for r in conn.execute("""SELECT w.student_id::text,w.frozen_at,w.freeze_reason,s.display_name,s.email FROM referral_wallets w JOIN students s ON s.id=w.student_id ORDER BY w.frozen_at DESC NULLS LAST LIMIT 100""").fetchall()]
    for p in payouts: p["requested_at"]=str(p["requested_at"])
    for w in wallets: w["frozen_at"]=str(w["frozen_at"]) if w["frozen_at"] else None
    return {"payouts":payouts,"flagged_earnings":flagged,"wallets":wallets,
            "announce":ANNOUNCE,"warning":"Check fraud flags, duplicate bank and name mismatch before manual payout. Manual refunds outside Paystack do not auto-reverse."}

def admin_action(action, payout_id=None, student_id=None, note=None):
    with _conn() as conn:
        if action in ("approve","mark_paid","reject"):
            p=conn.execute("SELECT * FROM referral_payouts WHERE id=%s FOR UPDATE",(payout_id,)).fetchone()
            if not p: raise SideHustleError("not_found","Payout not found.",404)
            if action=="approve":
                if p["status"]!="requested": raise SideHustleError("bad_status","Only requested payouts can be approved.")
                conn.execute("UPDATE referral_payouts SET status='approved',decided_at=now(),admin_note=%s WHERE id=%s",(note,payout_id))
            elif action=="mark_paid":
                if p["status"] not in ("requested","approved"): raise SideHustleError("bad_status","Only requested or approved payouts can be marked paid.")
                conn.execute("UPDATE referral_payouts SET status='paid',paid_at=now(),decided_at=COALESCE(decided_at,now()),admin_note=%s WHERE id=%s",(note,payout_id))
                conn.execute("UPDATE referral_earnings SET status='paid' WHERE id IN (SELECT id FROM referral_earnings WHERE referrer_student_id=%s AND status='available' ORDER BY available_at LIMIT 1000)",(p["student_id"],))
            else:
                if p["status"] not in ("requested","approved"): raise SideHustleError("bad_status","This payout cannot be rejected now.")
                conn.execute("UPDATE referral_payouts SET status='rejected',decided_at=now(),admin_note=%s WHERE id=%s",(note,payout_id))
                pass  # earnings were never moved; balance frees automatically
            sid=p["student_id"]
        elif action in ("freeze","unfreeze"):
            conn.execute("INSERT INTO referral_wallets(student_id) VALUES(%s) ON CONFLICT DO NOTHING",(student_id,))
            if action=="freeze":
                conn.execute("UPDATE referral_wallets SET frozen_at=now(),freeze_reason=%s,updated_at=now() WHERE student_id=%s",(note or "Frozen by Emmanuel",student_id))
            else:
                conn.execute("UPDATE referral_wallets SET frozen_at=NULL,freeze_reason=NULL,updated_at=now() WHERE student_id=%s",(student_id,))
            sid=student_id
        else: raise SideHustleError("bad_action","Unknown Side Hustle action.")
        conn.execute("INSERT INTO referral_audit(student_id,action,detail) VALUES(%s,%s,%s)",(sid,action,note))
    return {"ok":True,"action":action}
