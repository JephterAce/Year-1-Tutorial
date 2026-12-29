"""Earnings analysis: revenue by product/day/status, CSV export."""
import csv, io
from database import connection as connect

def _cols(conn,table):
    try:
        rows=conn.execute("SELECT column_name FROM information_schema.columns WHERE table_name=%s",(table,)).fetchall()
        return {r["column_name"] if isinstance(r,dict) else r[0] for r in rows}
    except Exception: return set()

def finance_summary(days=30):
    days=max(1,min(int(days or 30),365))
    out={"days":days,"currency":"NGN","total_naira":0,"paid_count":0,"by_product":[],"by_day":[],"by_status":[],"note":"Successful/paid Paystack transactions recorded in Think Tank. PSB earnings: bot /earnings or /stats."}
    try:
        with connect() as conn:
            cols=_cols(conn,"payment_transactions")
            if not cols: return out
            amt="amount_kobo" if "amount_kobo" in cols else "amount"
            prod="product_code" if "product_code" in cols else ("audio_style" if "audio_style" in cols else "'unknown'")
            datec="created_at" if "created_at" in cols else ("paid_at" if "paid_at" in cols else None)
            status="status" if "status" in cols else "'paid'"
            where=f"WHERE {datec} >= NOW() - (%s||' days')::interval" if datec else ""
            params=(str(days),) if datec else ()
            def q(sql,p=params):
                return [dict(r) for r in conn.execute(sql,p).fetchall()]
            out["by_status"]=q(f"SELECT {status} status,COUNT(*) count,COALESCE(SUM({amt}),0)/100.0 naira FROM payment_transactions {where} GROUP BY 1 ORDER BY 3 DESC")
            paid=[r for r in out["by_status"] if str(r["status"]).lower() in ("paid","success","successful","completed")]
            out["total_naira"]=float(sum(float(r["naira"] or 0) for r in paid)); out["paid_count"]=sum(int(r["count"]) for r in paid)
            pw=(where+" AND " if where else "WHERE ")+f"lower({status}::text) IN ('paid','success','successful','completed')"
            out["by_product"]=q(f"SELECT {prod} product,COUNT(*) count,COALESCE(SUM({amt}),0)/100.0 naira FROM payment_transactions {pw} GROUP BY 1 ORDER BY 3 DESC")
            if datec:
                out["by_day"]=q(f"SELECT to_char({datec}::date,'YYYY-MM-DD') day,COUNT(*) count,COALESCE(SUM({amt}),0)/100.0 naira FROM payment_transactions {pw} GROUP BY 1 ORDER BY 1")
            for k in ("by_product","by_day","by_status"):
                for r in out[k]: r["naira"]=float(r["naira"] or 0); r["count"]=int(r["count"])
    except Exception as e:
        out["error"]="finance_unavailable"; out["detail"]=str(e)[:200]
    return out

def finance_csv(days=30):
    s=finance_summary(days); buf=io.StringIO(); w=csv.writer(buf)
    w.writerow(["project","section","label","count","amount_naira"])
    w.writerow(["Think Tank","total",f"last {s['days']} days",s["paid_count"],s["total_naira"]])
    for r in s["by_product"]: w.writerow(["Think Tank","product",r.get("product"),r["count"],r["naira"]])
    for r in s["by_day"]: w.writerow(["Think Tank","day",r.get("day"),r["count"],r["naira"]])
    for r in s["by_status"]: w.writerow(["Think Tank","status",r.get("status"),r["count"],r["naira"]])
    w.writerow(["PSB","note","Use bot /earnings for live PSB totals","",""])
    return buf.getvalue()
