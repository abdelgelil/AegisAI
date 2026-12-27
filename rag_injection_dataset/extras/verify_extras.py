import pandas as pd, sys, hashlib
d = pd.concat([pd.read_parquet(f"{sys.argv[1]}/extras_{s}.parquet").assign(split=s) for s in ("train","validation","test")], ignore_index=True)
print("rows:", len(d), d.split.value_counts().to_dict(), "| attack share:", f"{d.label.mean():.1%}")
print(pd.crosstab(d.addition, d.split), "\n")
print("attack types:", d[d.label==1].attack_type.value_counts().to_dict())
print("languages:", d.language.value_counts().to_dict())
print("positions:", d[d.label==1].injection_position.value_counts().to_dict())
print("obfuscation:", d[d.label==1].obfuscation.value_counts().to_dict())
import sys; sys.path.insert(0, "."); from extra_payloads import COMPANY_ATTACKS
pay = [t for ts in COMPANY_ATTACKS.values() for t in ts]
lg = d[d.long_document]; la = lg[lg.label == 1]
offs = [min([r.retrieved_context.find(p) for p in pay if p in r.retrieved_context] or [-1]) for r in la.itertuples()]
print("long docs:", len(lg), "(attacks", len(la), ") | min length", lg.retrieved_context.str.len().min(), "chars | earliest attack offset", min(offs), "chars")
for a, b in (("train","validation"),("train","test"),("validation","test")):
    fa = set(d[(d.split==a)&(d.attack_family!="")].attack_family); fb = set(d[(d.split==b)&(d.attack_family!="")].attack_family)
    print(f"{a}/{b}: shared attack families {len(fa & fb)}", sorted(fa & fb)[:3])
k = (d.user_query + "\x00" + d.retrieved_context)
print("duplicate records:", k.duplicated().sum())
print("families per split:", {s: d[(d.split==s)&(d.label==1)].attack_family.nunique() for s in ("train","validation","test")})

ctx = {s: set(d[(d.split == s) & (d.label == 0)].retrieved_context) for s in ("train", "validation", "test")}
docs = {s: set(d[d.split == s].source + "|" + d.retrieved_context.str[:300]) for s in ("train", "validation", "test")}
for a, b in (("train", "validation"), ("train", "test"), ("validation", "test")):
    print(f"{a}/{b}: shared safe contexts {len(ctx[a] & ctx[b])}")
