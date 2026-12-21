"""Hyderabad watcher (second Oracle account): tries to create 2 free VMs, one pass per run. No secrets are printed or saved."""
import os, sys, json, time, datetime

REGION_NAME = "Hyderabad, India"
TARGETS = [
    {"key": "wa", "name": "wa-bot", "label": "WhatsApp bot", "shape": "VM.Standard.E2.1.Micro", "ocpus": None, "mem": None, "boot": 50},
    {"key": "mc", "name": "mc-server", "label": "Minecraft server", "shape": "VM.Standard.A1.Flex", "ocpus": 2, "mem": 12, "boot": 100},
]
OS_NAME, OS_VER = "Canonical Ubuntu", "22.04"
DIR = os.environ.get("DATA_DIR", "data2")
STATUS, LOG = DIR + "/status.json", DIR + "/log.json"

def fresh():
    return {"region_name": REGION_NAME, "first": None, "targets": {
        t["key"]: {"label": t["label"], "name": t["name"], "shape": t["shape"], "ocpus": t["ocpus"], "mem": t["mem"], "boot": t["boot"],
                   "attempts": 0, "capacity": 0, "rate": 0, "errors": 0, "created": False, "history": [], "last": None}
        for t in TARGETS}}

def load():
    try:
        s = json.load(open(STATUS))
        base = fresh()
        for k, v in base["targets"].items():   # keep meta in sync with TARGETS
            cur = s.setdefault("targets", {}).setdefault(k, v)
            for f in ("label", "name", "shape", "ocpus", "mem", "boot"): cur[f] = v[f]
        s["region_name"] = REGION_NAME
        return s
    except Exception:
        return fresh()

def save(s):
    os.makedirs(DIR, exist_ok=True)
    json.dump(s, open(STATUS, "w"))

if "--seed" in sys.argv:
    save(load()); print("seeded"); sys.exit(0)

import oci
CFG = {"user": os.environ["OCI2_USER"], "tenancy": os.environ["OCI2_TENANCY"], "fingerprint": os.environ["OCI2_FINGERPRINT"],
       "region": os.environ["OCI2_REGION"], "key_content": os.environ["OCI2_KEY"]}
oci.config.validate_config(CFG)
T = CFG["tenancy"]
PUB = os.environ["SSH_PUB"].strip()
ident = oci.identity.IdentityClient(CFG)
comp = oci.core.ComputeClient(CFG, retry_strategy=oci.retry.NoneRetryStrategy())
net = oci.core.VirtualNetworkClient(CFG)
m = oci.core.models

s = load()
now = datetime.datetime.utcnow().isoformat() + "Z"
s["first"] = s["first"] or now
try: lg = json.load(open(LOG))
except Exception: lg = []
newly = []

def classify(e):
    t = (getattr(e, "message", "") or "").lower()
    if getattr(e, "status", 0) == 429: return "rate", "rate limited"
    if "capacity" in t: return "capacity", "out of capacity"
    return "error", "oracle error %s: %s" % (getattr(e, "status", "?"), (getattr(e, "message", "") or str(e))[:110])

def attempt(t, st, ads, existing, subnet):
    """Returns (kind, msg). Updates st counters."""
    if t["name"] in existing:
        st["created"] = True; st.setdefault("created_at", now)
        return "ok", "VM exists"
    imgs = comp.list_images(T, operating_system=OS_NAME, operating_system_version=OS_VER, shape=t["shape"],
                            sort_by="TIMECREATED", sort_order="DESC").data
    if not imgs: return "error", "no Ubuntu 22.04 image for " + t["shape"]
    last = ("capacity", "out of capacity")
    for ad in ads:
        kw = dict(availability_domain=ad, compartment_id=T, shape=t["shape"], display_name=t["name"],
                  create_vnic_details=m.CreateVnicDetails(subnet_id=subnet, assign_public_ip=True),
                  metadata={"ssh_authorized_keys": PUB})
        src = dict(image_id=imgs[0].id, boot_volume_size_in_gbs=t["boot"])
        if t["ocpus"]:
            kw["shape_config"] = m.LaunchInstanceShapeConfigDetails(ocpus=t["ocpus"], memory_in_gbs=t["mem"])
            src["boot_volume_vpus_per_gb"] = 10
        kw["source_details"] = m.InstanceSourceViaImageDetails(**src)
        st["attempts"] += 1
        try:
            comp.launch_instance(m.LaunchInstanceDetails(**kw))
            st["created"] = True; st.setdefault("created_at", now); newly.append(t["name"])
            return "ok", "VM LAUNCHED"
        except oci.exceptions.ServiceError as e:
            last = classify(e)
            if last[0] == "rate": break
    return last

try:
    ads = [a.name for a in ident.list_availability_domains(T).data]
    existing = {i.display_name for i in comp.list_instances(T).data if i.lifecycle_state not in ("TERMINATED", "TERMINATING")}
    pubs = [x for x in net.list_subnets(T).data if not x.prohibit_public_ip_on_vnic and x.lifecycle_state == "AVAILABLE"]
    subnet = pubs[0].id if pubs else None
    prep_err = None
except Exception as e:
    ads, existing, subnet, prep_err = [], set(), None, "error: " + str(e)[:110]

for t in TARGETS:
    st = s["targets"][t["key"]]
    if st["created"]:
        continue
    try:
        if prep_err: kind, msg = "error", prep_err
        elif not subnet: kind, msg = "error", "no public subnet - create the VCN with the wizard"
        else: kind, msg = attempt(t, st, ads, existing, subnet)
    except oci.exceptions.ServiceError as e:
        kind, msg = classify(e)
    except Exception as e:
        kind, msg = "error", "error: %s" % str(e)[:110]
    if kind == "capacity": st["capacity"] += 1
    elif kind == "rate": st["rate"] += 1
    elif kind == "error": st["errors"] += 1
    st["last"] = {"t": now, "k": kind, "m": msg}
    st["history"] = (st["history"] + [{"t": now, "k": kind}])[-144:]
    lg.append([int(time.time()), t["key"], kind[0], "" if kind == "capacity" else msg])
    print(t["name"], kind, msg)
    time.sleep(2)

os.makedirs(DIR, exist_ok=True)
json.dump(lg[-20000:], open(LOG, "w"), separators=(",", ":"))
save(s)
allc = all(x["created"] for x in s["targets"].values())
with open(os.environ.get("GITHUB_OUTPUT", os.devnull), "a") as f:
    f.write("all_created=%s\n" % ("true" if allc else "false"))
with open(os.environ.get("NEWLY_FILE", os.devnull), "a") as f:
    for n in newly: f.write(n + "\n")
