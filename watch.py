"""One attempt to create the free Oracle VM. Run every 5 min by GitHub Actions. No secrets are printed or saved."""
import os, json, time, datetime
import oci

SHAPE, OCPUS, MEM, BOOT_GB, VPU = "VM.Standard.A1.Flex", 2, 12, 100, 10
NAME, SUBNET_NAME = "mc-test", "public subnet-mc-vcn"
OS_NAME, OS_VER = "Canonical Ubuntu", "22.04"
STATUS = "data/status.json"
LOG = "data/log.json"

CFG = {"user": os.environ["OCI_USER"], "tenancy": os.environ["OCI_TENANCY"],
       "fingerprint": os.environ["OCI_FINGERPRINT"], "region": os.environ["OCI_REGION"],
       "key_content": os.environ["OCI_KEY"]}
oci.config.validate_config(CFG)
T = CFG["tenancy"]
PUB = os.environ["SSH_PUB"].strip()
ident = oci.identity.IdentityClient(CFG)
comp = oci.core.ComputeClient(CFG, retry_strategy=oci.retry.NoneRetryStrategy())
net = oci.core.VirtualNetworkClient(CFG)

def load():
    try: return json.load(open(STATUS))
    except Exception: return {"attempts": 0, "capacity": 0, "rate": 0, "errors": 0, "created": False, "history": [], "first": None}

def save(s):
    os.makedirs("data", exist_ok=True)
    json.dump(s, open(STATUS, "w"))

s = load()
now = datetime.datetime.utcnow().isoformat() + "Z"
s["first"] = s["first"] or now
kind, msg = "error", ""
try:
    if s.get("created"):
        kind, msg = "ok", "VM already created"
    else:
        ad = ident.list_availability_domains(T).data[0].name
        existing = [i for i in comp.list_instances(T).data
                    if i.display_name == NAME and i.lifecycle_state not in ("TERMINATED", "TERMINATING")]
        if existing:
            s["created"] = True; s.setdefault("created_at", now); kind, msg = "ok", "VM exists (%s)" % existing[0].lifecycle_state
        else:
            subnet = next(x for x in net.list_subnets(T).data if x.display_name == SUBNET_NAME).id
            img = comp.list_images(T, operating_system=OS_NAME, operating_system_version=OS_VER, shape=SHAPE,
                                   sort_by="TIMECREATED", sort_order="DESC").data[0].id
            m = oci.core.models
            d = m.LaunchInstanceDetails(
                availability_domain=ad, compartment_id=T, shape=SHAPE, display_name=NAME,
                shape_config=m.LaunchInstanceShapeConfigDetails(ocpus=OCPUS, memory_in_gbs=MEM),
                source_details=m.InstanceSourceViaImageDetails(image_id=img, boot_volume_size_in_gbs=BOOT_GB, boot_volume_vpus_per_gb=VPU),
                create_vnic_details=m.CreateVnicDetails(subnet_id=subnet, assign_public_ip=True),
                metadata={"ssh_authorized_keys": PUB})
            s["attempts"] += 1
            comp.launch_instance(d)
            s["created"] = True; s.setdefault("created_at", now); kind, msg = "ok", "VM LAUNCHED"
except oci.exceptions.ServiceError as e:
    t = (e.message or "").lower()
    if e.status == 429: kind, msg = "rate", "rate limited"; s["rate"] += 1
    elif "capacity" in t: kind, msg = "capacity", "out of capacity"; s["capacity"] += 1
    else: kind, msg = "error", "oracle error %s: %s" % (e.status, (e.message or "")[:100]); s["errors"] += 1
except Exception as e:
    kind, msg = "error", "error: %s" % str(e)[:100]; s["errors"] += 1

prev = (s.get("last") or {}).get("k")
s["last"] = {"t": now, "k": kind, "m": msg}
try: lg = json.load(open(LOG))
except Exception: lg = []
lg.append([int(time.time()), kind[0], "" if kind == "capacity" else msg])
json.dump(lg[-20000:], open(LOG, "w"), separators=(",", ":"))
s["history"] = (s["history"] + [{"t": now, "k": kind}])[-288:]
save(s)
print(kind, msg)
with open(os.environ.get("GITHUB_OUTPUT", os.devnull), "a") as f:
    f.write("created=%s\n" % ("true" if s["created"] else "false"))
    f.write("kind=%s\n" % kind)
    f.write("notify=%s\n" % ("created" if (kind == "ok" and s["created"] and "LAUNCHED" in msg) else ("error" if kind == "error" and prev != "error" else "")))
