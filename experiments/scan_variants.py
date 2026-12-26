"""Small post-development diagnostic set. Run python -m experiments.scan_variants."""
import json

from proof_forge.sequence import analyze_scan


cases = [
    ("reversed max arguments",1,"p, q = 0, 0","p, q = q, max(x+p, q)","q"),
    ("save old best",1,"q, p = 0, 0","save = q; q = max(x+p, q); p = save","q"),
    ("three state shift",2,"a,b,c = 0,0,0","c,b,a = max(a+x,c),c,b","c"),
    ("equivalent negative state",1,"p,q = 0,0","p,q = q,min(p-x,q)","-q"),
    ("order bug",1,"p,q = 0,0","p=q; q=max(q,p+x)","q"),
    ("discard earlier reward",2,"a,b,c = 0,0,0","a,b,c = b,c,max(c,x)","c"),
]


def main():
    for label, k, start, update, ret in cases:
        src = (f"def solve(values):\n    {start}\n    for x in values:\n"
               f"        {update}\n    return {ret}")
        res = analyze_scan(src, f'[sequence]\ngoal="gap{k}"', 8)
        print(json.dumps(dict(case=label, status=res["status"], evidence=res.get("evidence"))))


if __name__ == "__main__":
    main()
