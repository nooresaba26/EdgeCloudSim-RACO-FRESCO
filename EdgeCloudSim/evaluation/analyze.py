"""Rebuild tables and verify paired workloads, archived RACO traces and FRESCO choices."""
import argparse
import csv
import gzip
import hashlib
import json
import math
from collections import Counter, defaultdict
from pathlib import Path
from statistics import fmean, stdev
from run import design, key, REPO, TWO, DEFAULT, FULL, POLICIES

SOURCE = Path(__file__).parent
SEEDS = range(1001,1031)
PRIMARY = ["usable", "failed", "assigned_success", "refused", "rep_refused","cap_refused","physical_refused",
           "resource_refused","fallback","usable_per_second","accepted_latency","accepted_p95","mean_pending",
           "post_h1","post_h1_share","invalid","timeout"]
def check(ok, msg):
    if not ok: raise ValueError(msg)
def write(path, rows):
    with path.open("w",newline="",encoding="utf-8") as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader(); w.writerows(rows)
def read(path):
    with path.open(newline="",encoding="utf-8") as f: return list(csv.DictReader(f))
def digest(rows,names):
    h=hashlib.sha256()
    for row in rows:
        h.update((",".join(row[k] for k in names)+"\n").encode())
    return h.hexdigest()
def rate(x,n):
    return 100*x/n if n else None
def summary(values):
    values=[v for v in values if v is not None]
    n=len(values)
    if n==0: return dict(n=0,mean=None,lo95=None,hi95=None)
    avg=fmean(values)
    if n==1: return dict(n=n,mean=avg,lo95=None,hi95=None)
    t=[12.706,4.303,3.182,2.776,2.571,2.447,2.365,2.306,2.262,2.228,2.201,2.179,
       2.160,2.145,2.131,2.120,2.110,2.101,2.093,2.086,2.080,2.074,2.069,2.064,
       2.060,2.056,2.052,2.048,2.04523][n-2]
    half=t*stdev(values)/math.sqrt(n)
    return dict(n=n,mean=avg,lo95=avg-half,hi95=avg+half)
def parse_list(value):
    return [x.split(":") for x in value.split("|")] if value else []

def audit_fresco(rows, policy, delay):
    k = int(policy.split("_")[1][1:])
    fallback = policy.endswith("fallback")
    verified_only = policy.endswith("verified")
    bat=defaultdict(lambda:1000.)
    reports=sorted((r for r in rows if r["host"]),key=lambda r:float(r["observed_s"]))
    rep=[500]*3
    j=0
    tie_skips=0
    # Same-host terminal reports at the same instant need their event order.
    # In this experiment each such group must have the same incentive.
    def incentive(r):
        if r["terminal"]=="OK" or (r["terminal"]=="INVALID" and not verified_only):
            slack=1-(float(r["terminal_s"])-float(r["assigned_s"])-0.15)/(float(r["deadline_s"])-float(r["assigned_s"]))
            return round(1000*max(0,min(1,slack)))
        return 0
    duplicate_times=defaultdict(set)
    for r in reports: duplicate_times[r["host"],r["observed_s"]].add(incentive(r))
    check(all(len(v)==1 for v in duplicate_times.values()),"Ambiguous same-host report order")
    for r in rows:
        t=float(r["arrival_s"])
        while j<len(reports) and float(reports[j]["observed_s"])<t:
            q=reports[j]; i=int(q["host"])
            rep[i]=(700*rep[i]+300*incentive(q))//1000; j+=1
        pool={int(i):float(v) for i,v in parse_list(r["fresco_pool"])}
        if not pool:
            check(r["host"]=="" and r["terminal"]=="NO_FEASIBLE","network refusal")
            continue
        if j<len(reports) and float(reports[j]["observed_s"])==t: tie_skips+=1
        else: check(all(pool[i]==v/1000 for i,v in enumerate(rep)), "reputation "+str(r))
        check(abs(bat[r["device"]]-float(r["battery_before_j"]))<1e-7,"battery")
        threshold=sorted(pool.values(),reverse=True)[min(k,len(pool))-1]
        opts={int(i):(float(rt),float(e),float(p)) for i,rt,e,p in parse_list(r["fresco_candidates"])}
        allowed=[i for i in opts if pool[i]>=threshold]
        if not allowed and opts:
            if fallback:
                allowed=list(opts)
                check(r["fresco_choice"]=="fallback","fallback")
            else: check(r["terminal"]=="REP_FILTER","reputation refusal")
        if allowed:
            def score(i):
                rt,e,p=opts[i]
                return (0.5*rt+0.4*e+0.1*p,i)
            i=min(allowed,key=score)
            check(str(i)==r["host"],"argmin")
            check(r["cap_before"]=="" and float(r["r_before"])==pool[i],"score at decision")
            check(abs(float(r["predicted_s"])-opts[i][0]-0.15)<1e-9,"response time")
            check(opts[i][1]<bat[r["device"]],"battery feasibility")
            bat[r["device"]]-=opts[i][1]
        else: check(not r["host"],"unexpected assignment")
    return tie_skips

def measure(c, seed, root, old_hash):
    p,n,d,f=c
    with gzip.open(root/"raw"/key(c)/f"seed-{seed}.csv.gz","rt",newline="") as file:
        reader=csv.DictReader(file);rows=list(reader); names=reader.fieldnames
    workload=digest(rows,names[:10])
    before=[r for r in rows if float(r["arrival_s"])<75]
    pre_hash=digest(before,["task","host","assigned_s","r_before","u_before","cap_before","fresco_choice"])
    skips=0
    if p==FULL:
        legacy=digest([dict(zip(names,names)),*rows],names[:25])
        check(legacy==old_hash[key(c),seed],"original trace differs")
    else: skips=audit_fresco(rows,p,d)
    counts=Counter(r["terminal"] for r in rows)
    assigned=[r for r in rows if r["host"]]
    for r in assigned:
        ok=bool(r["verified_s"]) and r["verified_correct"]=="1" and float(r["verified_s"])<=float(r["deadline_s"])
        check((r["terminal"]=="OK")==ok,"device success")
        check(float(r["observed_s"])<180 and abs(float(r["observed_s"])-float(r["terminal_s"])-d-
              (1e-6 if r["terminal"]=="TIMEOUT" else 0))<1e-7,"report time")
        check(float(r["predicted_s"])<=float(r["deadline_s"])-float(r["assigned_s"])+1e-9,"deadline feasibility")
    a=len(assigned); o=len(rows); s=counts["OK"]
    refused=sum(counts[x] for x in ("CAP_FULL","NO_FEASIBLE","REP_FILTER","FRESCO_RESOURCE"))
    check(o==a+refused and a==sum(counts[x] for x in ("OK","TIMEOUT","INVALID","BANDWIDTH","EXEC_FAILURE")),"conservation")
    ts=sorted(float(r["verified_s"])-float(r["arrival_s"]) for r in assigned if r["terminal"]=="OK")
    q=(len(ts)-1)*.95
    after=[r for r in rows if float(r["arrival_s"])>=75]; h1=sum(r["host"]=="1" for r in after)
    metrics=dict(usable=rate(s,o),failed=rate(a-s,o),assigned_success=rate(s,a),refused=rate(refused,o),
            rep_refused=rate(counts["REP_FILTER"],o),cap_refused=rate(counts["CAP_FULL"],o),
            physical_refused=rate(counts["NO_FEASIBLE"],o),resource_refused=rate(counts["FRESCO_RESOURCE"],o),
            fallback=rate(sum(r["fresco_choice"]=="fallback" for r in rows),o),usable_per_second=s/180,
            accepted_latency=fmean(ts) if ts else None,accepted_p95=(ts[int(q)]+(q-int(q))*(ts[math.ceil(q)]-ts[int(q)])) if ts else None,
            mean_pending=sum(float(r["observed_s"])-float(r["assigned_s"]) for r in assigned)/180,
            post_h1=rate(h1,len(after)),post_h1_share=rate(h1,sum(bool(r["host"]) for r in after)),
            invalid=rate(counts["INVALID"],o),timeout=rate(counts["TIMEOUT"],o))
    return dict(policy=p,devices=n,delay=d,fault=f,seed=seed,workload=workload,prechange=pre_hash,offered=o,
                assigned=a,accepted=s,failed_count=a-s,refusals=refused,tied_decisions=skips,**metrics)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,default=REPO.parent/"rerun")
    out=parser.parse_args().out; tables=out/"tables";tables.mkdir(exist_ok=True,parents=True)
    hashes={(r["setting"],int(r["seed"])):r["sha256"] for r in read(SOURCE/"archived_raco_hashes.csv")}
    cells=list(design()); series={}; runs=[]; paired=[]; means=[]; effects=[]; fingerprints={}; pre={}
    for c in cells:
        p,n,d,f=c
        obs={}
        for s in SEEDS:
            r=measure(c,s,out,hashes)
            check(fingerprints.setdefault((n,s),r["workload"])==r["workload"],"unpaired workload")
            check(pre.setdefault((p,n,d,s),r["prechange"])==r["prechange"],"fault affects pre-change choices")
            runs.append(r);obs[s]=r
        series[c]=obs
        for m in PRIMARY:
            means.append(dict(policy=p,devices=n,delay=d,fault=f,metric=m,**summary([a[m] for a in obs.values()])))
    def diff(c,s,m):
        _,n,d,f=c
        left=series[FULL,n,d,f][s][m];right=series[c][s][m]
        return None if left is None or right is None else left-right
    for c in cells:
        p,n,d,f=c
        if p==FULL: continue
        for m in PRIMARY:
            paired.append(dict(first=FULL,second=p,devices=n,delay=d,fault=f,metric=m,**summary([diff(c,s,m) for s in SEEDS])))
            ref=(p,n,0,f) if f=="SEVERE" and n==12 and d!=0 else None
            if ref in series:
                values=[(diff(c,s,m),diff(ref,s,m)) for s in SEEDS]
                effects.append(dict(comparison="delay_vs_0",second=p,devices=n,delay=d,fault=f,metric=m,
                                    **summary([a-b for a,b in values if a is not None and b is not None])))
            ref=(p,n,d,"NORMAL")
            if f!="NORMAL" and ref in series:
                values=[(diff(c,s,m),diff(ref,s,m)) for s in SEEDS]
                effects.append(dict(comparison="fault_vs_normal",second=p,devices=n,delay=d,fault=f,metric=m,
                                    **summary([a-b for a,b in values if a is not None and b is not None])))
    # Pair every old A–D configuration to both FRESCO controls under the same external condition.
    legacy=defaultdict(list)
    shortest_matches=0
    for r in read(SOURCE/"archived_run_metrics.csv"):
        n=int(r["devices"]);d=int(r["feedback"]);f=r["fault"];s=int(r["seed"])
        check(r["workload_sha256"]==fingerprints[n,s],"archived workload")
        if r["policy"]=="SHORTEST":
            observed=series[DEFAULT,n,d,f][s]
            for m in ("offered","assigned","accepted"):
                check(int(r[m])==observed[m],"shortest-score control")
            check(int(r["failed"])==observed["failed_count"],"shortest failures")
            shortest_matches+=1
        for p in (TWO,DEFAULT):
            for m,old_m in (("usable","offered_success_pct"),("failed","failed_per100_offered"),("assigned_success","assigned_success_pct")):
                legacy[r["setting"],r["experiments"],p,m].append(float(r[old_m])-series[p,n,d,f][s][m])
    legacy_rows=[dict(archived_setting=t,stages=e,second=p,metric=m,**summary(v)) for (t,e,p,m),v in legacy.items()]
    wide=[]
    for c in cells:
        p,n,d,f=c
        wide.append(dict(policy=p,devices=n,delay=d,fault=f,seeds=len(series[c]),
                         **{m:summary([r[m] for r in series[c].values()])["mean"] for m in PRIMARY}))
    write(tables/"settings_summary.csv",wide)
    write(tables/"run_metrics.csv",runs); write(tables/"policy_means.csv",means)
    write(tables/"paired_differences.csv",paired);write(tables/"paired_interactions.csv",effects)
    write(tables/"archived_A_to_D_comparisons.csv",legacy_rows)
    pilot=[measure((p,12,3,"SEVERE"),42,out/"pilot",hashes) for p in POLICIES]
    write(tables/"pilot.csv",pilot)
    checks=dict(settings=len(cells),runs=len(runs),offered_records=sum(r["offered"] for r in runs),
                distinct_workloads=len(set(fingerprints.values())),archived_raco_traces_matched=sum(r["policy"]==FULL for r in runs),
                archived_shortest_count_vectors_matched=shortest_matches,archived_pilot_matched=True,pending_at_end=0,reputation_checks_skipped_at_simultaneous_decisions=sum(r["tied_decisions"] for r in runs))
    (tables/"checks.json").write_text(json.dumps(checks,indent=2)); print(checks)
if __name__=="__main__": main()
