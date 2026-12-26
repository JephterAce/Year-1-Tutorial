"""Student suggestions: capture, analyse, rank, summarise for owner/Juno."""
import csv, io, re
from collections import Counter, defaultdict
from database import connection
CATEGORIES={"course","topic","practical","exam","feature","other"}
SECTIONS={"home","modules","lesson","test_centre","fun_zone","search","account","schools","other"}
CLASSES={"JSS1","JSS2","JSS3","SS1","SS2","SS3"}
STATUSES={"new","reviewed","planned","done","declined"}
THEMES={"practicals":"practical lab experiment apparatus titration dissection","exam prep":"exam jamb waec neco bece past question mock test driller","audio/video":"audio podcast video watch listen","more topics":"topic course subject lesson add more","difficulty":"hard difficult confusing explain simpler example","offline/low data":"offline data download low","fun/games":"game battle quiz fun leaderboard streak"}
class SuggestionError(ValueError):
    def __init__(self,code,status=400): super().__init__(code);self.code=code;self.status=status
def _clean(v,lo,hi,code):
    v=re.sub(r"\s+"," ",v.strip()) if isinstance(v,str) else ""
    if not lo<=len(v)<=hi: raise SuggestionError(code)
    return v
def validate(data):
    data=data or {}
    cat=str(data.get("category") or "topic").lower(); sec=str(data.get("section") or "other").lower()
    if cat not in CATEGORIES: raise SuggestionError("invalid_category")
    if sec not in SECTIONS: sec="other"
    cls=str(data.get("class_level") or "").upper() or None
    if cls and cls not in CLASSES: raise SuggestionError("invalid_class_level")
    return {"category":cat,"section":sec,"class_level":cls,
      "subject":_clean(data.get("subject") or "",0,80,"invalid_subject") or None,
      "title":_clean(data.get("title"),3,140,"invalid_title"),
      "details":_clean(data.get("details") or "",0,1000,"invalid_details") or None,
      "context_url":_clean(data.get("context_url") or "",0,300,"invalid_context") or None}
def create_suggestion(student_id,student_class,data):
    v=validate(data); v["class_level"]=v["class_level"] or (student_class if student_class in CLASSES else None)
    with connection() as conn:
        recent=conn.execute("SELECT count(*) n FROM student_suggestions WHERE student_id=%s AND created_at>now()-interval '1 hour'",(student_id,)).fetchone()
        if recent and int(recent["n"])>=10: raise SuggestionError("too_many_suggestions",429)
        row=conn.execute("""INSERT INTO student_suggestions(student_id,category,section,class_level,subject,title,details,context_url)
          VALUES(%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id,created_at""",
          (student_id,v["category"],v["section"],v["class_level"],v["subject"],v["title"],v["details"],v["context_url"])).fetchone()
    return {"id":str(row["id"]),"status":"new","message":"Thank you, your suggestion don land. We read every one and the strongest ideas shape what we build next."}
def _norm(s): return re.sub(r"[^a-z0-9 ]","",re.sub(r"\s+"," ",str(s).lower())).strip()
def summarize(rows):
    rows=list(rows); total=len(rows)
    by=lambda k: dict(Counter(str(r.get(k) or "unspecified") for r in rows).most_common())
    groups={}
    for r in rows:
        key=_norm(r.get("title")) or "untitled"; g=groups.setdefault(key,{"title":r.get("title"),"count":0,"students":set(),"categories":Counter(),"subjects":Counter(),"classes":Counter(),"latest":None})
        g["count"]+=1; g["students"].add(str(r.get("student_id"))); g["categories"][r.get("category")]+=1
        if r.get("subject"): g["subjects"][r["subject"]]+=1
        if r.get("class_level"): g["classes"][r["class_level"]]+=1
        g["latest"]=max(filter(None,[g["latest"],str(r.get("created_at") or "")]),default=None)
    ranked=sorted(groups.values(),key=lambda g:(len(g["students"]),g["count"]),reverse=True)[:20]
    ranked=[{"rank":i+1,"title":g["title"],"suggestions":g["count"],"students":len(g["students"]),
      "category":g["categories"].most_common(1)[0][0] if g["categories"] else None,
      "subject":g["subjects"].most_common(1)[0][0] if g["subjects"] else None,
      "classes":dict(g["classes"]),"latest":g["latest"]} for i,g in enumerate(ranked)]
    themes=[]
    for name,words in THEMES.items():
        n=sum(1 for r in rows if any(w in _norm((r.get("title") or "")+" "+(r.get("details") or "")) for w in words.split()))
        if n: themes.append({"theme":name,"count":n,"percent":round(100*n/total) if total else 0})
    themes.sort(key=lambda x:-x["count"])
    newest=[{k:(str(r[k]) if k in("id","student_id","created_at") and r.get(k) else r.get(k)) for k in("id","category","section","class_level","subject","title","details","status","created_at")} for r in rows[:20]]
    brief=(f"{total} suggestion(s). Top ask: {ranked[0]['title']} ({ranked[0]['students']} student(s))." if ranked else "No suggestions yet.")
    return {"total":total,"brief":brief,"themes":themes,"by_category":by("category"),"by_section":by("section"),
      "by_class":by("class_level"),"by_subject":by("subject"),"by_status":by("status"),"top_ranked":ranked,"newest":newest}
def admin_summary(days=30):
    days=max(1,min(int(days or 30),365))
    with connection() as conn:
        rows=conn.execute("""SELECT id,student_id,category,section,class_level,subject,title,details,status,created_at
          FROM student_suggestions WHERE created_at>now()-(%s||' days')::interval ORDER BY created_at DESC LIMIT 2000""",(str(days),)).fetchall()
    out=summarize(rows); out["days"]=days; out["digest"]=digest_text(out); return out
def digest_text(s):
    lines=[f"Think Tank suggestions: {s['total']} in last {s.get('days',30)} days ({s['brief']})"]
    for r in s["top_ranked"][:5]: lines.append(f"{r['rank']}. {r['title']} — {r['students']} student(s), {r['category'] or ''} {r['subject'] or ''}".strip())
    if s["themes"]: lines.append("Themes: "+", ".join(f"{t['theme']} {t['count']} ({t['percent']}%)" for t in s["themes"][:5]))
    lines.append("Full ranked view: /admin/suggestions")
    return "\n".join(lines)
def export_csv(days=365):
    s=admin_summary(days); buf=io.StringIO(); w=csv.writer(buf)
    w.writerow(["rank","title","students","suggestions","category","subject"])
    for r in s["top_ranked"]: w.writerow([r["rank"],r["title"],r["students"],r["suggestions"],r["category"],r["subject"]])
    return buf.getvalue()
def set_status(sid,status):
    if status not in STATUSES: raise SuggestionError("invalid_status")
    with connection() as conn:
        row=conn.execute("UPDATE student_suggestions SET status=%s,updated_at=now() WHERE id=%s RETURNING id,status",(status,sid)).fetchone()
    if not row: raise SuggestionError("suggestion_not_found",404)
    return {"id":str(row["id"]),"status":row["status"]}
