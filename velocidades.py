import json, urllib.request
PCT = [45, 45, 45, 45, 80, 50, 45, 35, 70, 55, 35, 45, 45, 45, 55, 60, 100, 40, 45, 35, 35, 100, 100, 65, 65, 40, 80, 100, 60, 90, 50, 50, 75, 100, 55, 50, 35, 35, 45, 50, 100, 50, 100, 40, 100, 100, 100, 100, 100, 100, 100, 100, 100, 100]
URL = "http://localhost:8080"
efs = json.load(urllib.request.urlopen(URL + "/api/efectos"))
efs = efs.get("efectos", efs) if isinstance(efs, dict) else efs
puestos = 0
for ef in efs:
    n = ef["n"]
    if n >= len(PCT) or ef.get("vel"): continue    # los que ya ajusto el usuario se respetan
    if PCT[n] == 100: continue
    c = "X %d %d %d %d" % (n, ef["dur"], ef["tema"], PCT[n])
    req = urllib.request.Request(URL + "/api/cmd", json.dumps({"c": c}).encode(), {"Content-Type": "application/json"})
    urllib.request.urlopen(req).read(); puestos += 1
print("ajustados", puestos, "de", len(efs))
