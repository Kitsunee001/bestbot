"""Deploy BestBot to an Oracle Cloud Always Free server (2026-12-07). The server sends alerts and saves paper data;
it never places orders.

Run it with the Python that has oci-cli, after signing in with
`oci session authenticate --region <home region> --profile-name bestbot`:
    C:\\Users\\Icarus\\oci-cli-venv\\Scripts\\python tools\\deploy_oci.py --region eu-paris-1

Each step reuses what already exists, matched by name, so running it again is safe (for example after Oracle
reclaims an idle server):
  1. Network: the VCN "bestbot-vcn", an internet gateway, a default route to it, and the subnet "bestbot-subnet".
     The default security list lets the server reach the internet and allows SSH in.
  2. Storage: the bucket "bestbot", holding dist/BestBot-server.zip, and a read link that expires after 7 days.
  3. An SSH key for you in ~/.ssh/bestbot_oci, created on this PC; only the public half goes to Oracle.
  4. The server "bestbot": VM.Standard.E2.1.Micro (Always Free) with Ubuntu 24.04. Its first boot runs
     deploy/oci_cloud_init.sh, which installs BestBot from the read link and starts it as a service.
  5. Then it reads the server's console log until BestBot reports that it is installed and running.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OCI = Path.home() / "oci-cli-venv" / "Scripts" / "oci.exe"
PACKAGE = ROOT / "dist" / "BestBot-server.zip"
USER_DATA = ROOT / "deploy" / "oci_cloud_init.sh"
SSH_KEY = Path.home() / ".ssh" / "bestbot_oci"
SHAPE = "VM.Standard.E2.1.Micro"
A = None


def oci(*args, parse: bool = True):
    cmd = [str(OCI), *args, "--auth", "security_token", "--profile", A.profile, "--region", A.region]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit(f"oci {' '.join(args[:3])} failed:\n{(r.stderr or r.stdout).strip()[:1500]}")
    return json.loads(r.stdout) if parse and r.stdout.strip() else r.stdout


def data(res):
    return res.get("data", res) if isinstance(res, dict) else res


def tenancy() -> str:
    text = (Path.home() / ".oci" / "config").read_text()
    section, out = None, {}
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("["):
            section = line.strip("[]")
        elif "=" in line and section == A.profile:
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    if "tenancy" not in out:
        raise SystemExit(f"No tenancy in profile [{A.profile}] of ~/.oci/config: sign in with oci session authenticate.")
    return out["tenancy"]


def network(t: str) -> str:
    vcns = data(oci("network", "vcn", "list", "--compartment-id", t, "--display-name", "bestbot-vcn"))
    vcn = vcns[0] if vcns else data(oci("network", "vcn", "create", "--compartment-id", t, "--display-name",
                                        "bestbot-vcn", "--cidr-blocks", '["10.0.0.0/16"]', "--wait-for-state",
                                        "AVAILABLE"))
    igws = data(oci("network", "internet-gateway", "list", "--compartment-id", t, "--vcn-id", vcn["id"]))
    igw = igws[0] if igws else data(oci("network", "internet-gateway", "create", "--compartment-id", t, "--vcn-id",
                                        vcn["id"], "--is-enabled", "true", "--display-name", "bestbot-igw",
                                        "--wait-for-state", "AVAILABLE"))
    rt = data(oci("network", "route-table", "get", "--rt-id", vcn["default-route-table-id"]))
    if not any(r.get("destination") == "0.0.0.0/0" for r in rt.get("route-rules", [])):
        rules = rt.get("route-rules", []) + [{"destination": "0.0.0.0/0", "destinationType": "CIDR_BLOCK",
                                               "networkEntityId": igw["id"]}]
        oci("network", "route-table", "update", "--rt-id", rt["id"], "--route-rules", json.dumps(rules), "--force")
    subs = data(oci("network", "subnet", "list", "--compartment-id", t, "--vcn-id", vcn["id"], "--display-name",
                    "bestbot-subnet"))
    sub = subs[0] if subs else data(oci("network", "subnet", "create", "--compartment-id", t, "--vcn-id", vcn["id"],
                                        "--cidr-block", "10.0.0.0/24", "--display-name", "bestbot-subnet",
                                        "--wait-for-state", "AVAILABLE"))
    print(f"network ready: {vcn['display-name']} / {sub['display-name']}")
    return sub["id"]


def package_link(t: str) -> str:
    if not PACKAGE.exists():
        raise SystemExit(f"{PACKAGE} is missing.")
    ns = data(oci("os", "ns", "get"))
    buckets = data(oci("os", "bucket", "list", "--compartment-id", t, "--all")) or []
    if not any(b["name"] == "bestbot" for b in buckets):
        oci("os", "bucket", "create", "--compartment-id", t, "--name", "bestbot")
    oci("os", "object", "put", "--bucket-name", "bestbot", "--file", str(PACKAGE), "--name", PACKAGE.name, "--force")
    expires = (datetime.now(timezone.utc) + timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%SZ")
    par = data(oci("os", "preauth-request", "create", "--bucket-name", "bestbot", "--name",
                   f"bestbot-zip-{int(time.time())}", "--access-type", "ObjectRead", "--object-name", PACKAGE.name,
                   "--time-expires", expires))
    print(f"package uploaded to bucket bestbot (namespace {ns}); read link expires {expires}")
    return f"https://objectstorage.{A.region}.oraclecloud.com{par['access-uri']}"


def ssh_key() -> Path:
    pub = SSH_KEY.with_suffix(".pub")
    if not pub.exists():
        SSH_KEY.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["ssh-keygen", "-t", "ed25519", "-N", "", "-C", "bestbot-oci", "-f", str(SSH_KEY)],
                       check=True, capture_output=True)
    return pub


def server(t: str, subnet: str, link: str) -> dict:
    found = [i for i in data(oci("compute", "instance", "list", "--compartment-id", t, "--display-name", "bestbot"))
             if i["lifecycle-state"] not in ("TERMINATED", "TERMINATING")]
    if found:
        print(f"server already exists: {found[0]['id']} ({found[0]['lifecycle-state']})")
        return found[0]
    ad = data(oci("iam", "availability-domain", "list", "--compartment-id", t))[0]["name"]
    images = data(oci("compute", "image", "list", "--compartment-id", t, "--operating-system", "Canonical Ubuntu",
                      "--operating-system-version", "24.04", "--shape", SHAPE, "--sort-by", "TIMECREATED",
                      "--sort-order", "DESC", "--limit", "1"))
    if not images:
        raise SystemExit("No Ubuntu 24.04 image found for the Always Free shape in this region.")
    ud = ROOT / "build" / "oci_user_data.sh"
    ud.parent.mkdir(parents=True, exist_ok=True)
    ud.write_text(USER_DATA.read_text(encoding="utf-8").replace("@PAR_URL@", link).replace("\r\n", "\n"),
                  encoding="utf-8", newline="\n")
    inst = data(oci("compute", "instance", "launch", "--compartment-id", t, "--availability-domain", ad,
                    "--shape", SHAPE, "--subnet-id", subnet, "--image-id", images[0]["id"], "--display-name",
                    "bestbot", "--assign-public-ip", "true", "--ssh-authorized-keys-file", str(ssh_key()),
                    "--user-data-file", str(ud), "--wait-for-state", "RUNNING"))
    print(f"server started: {inst['id']} ({images[0]['display-name']})")
    return inst


def watch(inst: dict) -> bool:
    print("waiting for BestBot to install on the server (usually 5-15 minutes)...")
    seen = ""
    for _ in range(40):
        time.sleep(30)
        cap = data(oci("compute", "console-history", "capture", "--instance-id", inst["id"]))
        for _ in range(10):
            time.sleep(3)
            if data(oci("compute", "console-history", "get", "--instance-console-history-id",
                        cap["id"]))["lifecycle-state"] == "SUCCEEDED":
                break
        text = oci("compute", "console-history", "get-content", "--instance-console-history-id", cap["id"],
                   "--length", "10000000", "--file", "-", parse=False)
        lines = [l for l in text.splitlines() if "BESTBOT" in l or "bestbot" in l.lower() or "OK " in l
                 or "FAIL" in l or "error" in l.lower()]
        new = "\n".join(lines[-40:])
        if new != seen:
            print(new[len(seen):] if new.startswith(seen) else new)
            seen = new
        if "BESTBOT STATUS SHOWN" in text:
            return True
    return False


def main():
    global A
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--region", required=True, help="your home region, e.g. eu-paris-1")
    ap.add_argument("--profile", default="bestbot")
    A = ap.parse_args()
    t = tenancy()
    subnet = network(t)
    link = package_link(t)
    inst = server(t, subnet, link)
    vnics = data(oci("compute", "instance", "list-vnics", "--instance-id", inst["id"]))
    ip = vnics[0].get("public-ip") if vnics else None
    ok = watch(inst)
    print(f"\nServer public IP: {ip}. SSH (for you): ssh -i {SSH_KEY} ubuntu@{ip}")
    print("BestBot is installed and running." if ok else "No confirmation yet: check the console log again later.")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
