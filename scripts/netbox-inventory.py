#!/usr/bin/env python3
"""netbox-inventory.py [env]: records the cluster in the NetBox of netbox-<env> (default: dev).

It writes what lasts, linked so that NetBox answers three questions about a
Service: whose it is, where it answers and which images its pods run.

- the cluster, in its site, and its node with role, platform and address
- the pod and service networks, in a VRF of their own
- one tenant per namespace that has a Service
- every Service that has a ClusterIP, with its ports, the images of the pods it selects and,
  when a Route exposes it, its URL, the tag exposed and a button that opens it

Pods are left out: their addresses change at every rollout. Each object it
records carries the tag microshift-sync, except the tags, fields and button it
sets up: a later run updates it. A Service, an address, a
network or a namespace gone from the cluster is deleted; the cluster, its node
and what describes them (site, roles, platform, fields) are only updated, so a
renamed one stays until it is deleted by hand. The home dashboard of the admin
user is replaced with one that opens on the cluster; on a new NetBox the script
logs in once as admin, which creates that dashboard. Nothing else in NetBox is
touched.
"""
import base64
import json
import re
import ssl
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request

TAG = "microshift-sync"
counts = {"created": 0, "updated": 0, "unchanged": 0, "deleted": 0}
# What a run may delete, in this order: a tenant goes after the objects it owns.
seen = {"ipam/services": set(), "ipam/ip-addresses": set(), "ipam/prefixes": set(), "tenancy/tenants": set()}
# The Route's certificate is issued by the cluster: the lab does not verify it, like curl -k.
TLS = ssl._create_unverified_context()


def oc(*args):
    result = subprocess.run(["oc", "--request-timeout=10s", *args, "-o", "json"], check=False, capture_output=True, text=True)
    if result.returncode:
        sys.exit(f"oc {' '.join(args)}: {result.stderr.strip()}")
    return json.loads(result.stdout)


def connect(namespace):
    """The address of NetBox and the credentials of its superuser, from the Route and the Secret of the namespace."""
    global secret, key, token, API
    secret = {name: base64.b64decode(value).decode() for name, value in oc("-n", namespace, "get", "secret", "netbox-secrets")["data"].items()}
    key, token = secret["api_key"], secret["api_token"]
    API = "https://" + oc("-n", namespace, "get", "route", namespace)["spec"]["host"] + "/api/"


def netbox(method, url, body=None):
    request = urllib.request.Request(
        url if url.startswith("https://") else API + url,
        method=method,
        data=None if body is None else json.dumps(body).encode(),
        headers={"Authorization": f"Bearer nbt_{key}.{token}", "Content-Type": "application/json", "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, context=TLS, timeout=30) as response:
            text = response.read()
    except urllib.error.HTTPError as error:
        sys.exit(f"NetBox answered {error.code} to {method} {url}: {error.read().decode()[:300]}")
    except OSError as error:
        sys.exit(f"NetBox did not answer {method} {url}: {error}")
    return json.loads(text) if text else None


def find(path, **query):
    url, results = f"{path}/?limit=1000&" + urllib.parse.urlencode(query), []
    while url:
        page = netbox("GET", url)
        results += page["results"]
        url = page["next"]
    return results


def plain(value):
    """What NetBox returns, in the form it accepts: an object becomes its id, a choice its value."""
    if isinstance(value, dict):
        if "id" in value:
            return value["id"]
        if "value" in value and "label" in value:
            return value["value"]
        return {name: plain(item) for name, item in value.items()}
    if isinstance(value, list):
        return sorted(plain(item) for item in value)
    return value


def ensure(path, query, body, tagged=True, is_exposed=None):
    """Create the object when the query finds none, or update the fields that differ. Returns its id.

    is_exposed adds or removes the tag exposed and leaves every other tag as it is.
    """
    found = find(path, **query)
    if is_exposed is not None:
        kept = [item["id"] for item in found[0]["tags"] if item["id"] != exposed] if found else [tag]
        body = body | {"tags": kept + [exposed] if is_exposed else kept}
    if not found:
        counts["created"] += 1
        # The tag is set at creation only: a tag someone adds by hand later is left alone.
        found = [netbox("POST", f"{path}/", {"tags": [tag]} | body if tagged and "tags" not in body else body)]
    else:
        changes = {name: value for name, value in body.items() if plain(found[0].get(name)) != plain(value)}
        counts["updated" if changes else "unchanged"] += 1
        if changes:
            netbox("PATCH", f"{path}/{found[0]['id']}/", changes)
    if path in seen:
        seen[path].add(found[0]["id"])
    return found[0]["id"]


def named(path, name, **fields):
    """An object found by its slug: a role, a group, a tenant."""
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return ensure(path, {"slug": slug}, {"name": name, "slug": slug, **fields})


def short(image):
    """netbox:v4.7.6-lab.1, or the start of the digest when the tag is latest or missing."""
    reference, _, digest = image.rsplit("/", 1)[-1].partition("@sha256:")
    name, _, version = reference.partition(":")
    return f"{name}:{version}" if version not in ("", "latest") else f"{name}@{digest[:12]}" if digest else reference


def custom_field(name, label, kind, **fields):
    ensure("extras/custom-fields", {"name": name},
           {"name": name, "label": label, "type": kind, "object_types": ["ipam.service"], "group_name": "MicroShift", **fields}, tagged=False)


def set_up():
    """The two tags, the fields a Service gets and the button that opens its Route."""
    global tag, exposed
    tag = ensure("extras/tags", {"slug": TAG},
                 {"name": TAG, "slug": TAG, "color": "2196f3", "description": "Written by scripts/netbox-inventory.py"}, tagged=False)
    exposed = ensure("extras/tags", {"slug": "exposed"},
                     {"name": "exposed", "slug": "exposed", "color": "ff9800", "description": "A Route exposes it outside the cluster"}, tagged=False)
    custom_field("route_url", "Route", "url", description="Where the Service answers from outside the cluster")
    custom_field("image", "Pod images", "text", description="The images of the pods the Service selects, as seen at the last run")
    custom_field("namespace", "Namespace", "object", related_object_type="tenancy.tenant")
    ensure("extras/custom-links", {"name": "Open the Route"}, {
        "name": "Open the Route", "object_types": ["ipam.service"], "enabled": True, "new_window": True, "button_class": "orange",
        "link_text": "{% if object.cf.route_url %}Open{% endif %}", "link_url": "{{ object.cf.route_url }}",
    }, tagged=False)


def record_cluster():
    """The site, the cluster, its node with its address, and the two networks in a VRF. Returns the ids that the rest of the script needs."""
    # MicroShift has one node.
    node = oc("get", "nodes")["items"][0]
    info, name = node["status"]["nodeInfo"], node["metadata"]["name"]
    # Keeps "cri-o 1.36.6": the build suffix starts with a date (-2026...).
    runtime = info["containerRuntimeVersion"].split("-2")[0].replace("://", " ")

    site = named("dcim/sites", "CRC lab", status="active", description="The laptop that runs the CRC virtual machine")
    team = named("tenancy/tenants", "Platform", description="Runs the cluster and its shared services")
    cluster = ensure("virtualization/clusters", {"name": "microshift"}, {
        "name": "microshift", "status": "active", "tenant": team, "scope_type": "dcim.site", "scope_id": site,
        "type": named("virtualization/cluster-types", "Kubernetes"), "group": named("virtualization/cluster-groups", "Lab"),
        "description": f"MicroShift on CRC, Kubernetes {info['kubeletVersion']}, {info['architecture']}",
    })
    vm = ensure("virtualization/virtual-machines", {"name": name, "cluster_id": cluster}, {
        "name": name, "cluster": cluster, "site": site, "status": "active", "tenant": team,
        "role": named("dcim/device-roles", "Kubernetes node", color="3f51b5", vm_role=True),
        "platform": named("dcim/platforms", info["osImage"].split(" (")[0]),
        "vcpus": float(node["status"]["capacity"]["cpu"]),
        "memory": int(node["status"]["capacity"]["memory"].removesuffix("Ki")) // 1024,
        "description": f"The only node: kubelet {info['kubeletVersion']}, {runtime}",
    })
    interface = ensure("virtualization/interfaces", {"virtual_machine_id": vm, "name": "eth0"}, {"virtual_machine": vm, "name": "eth0"})
    node_ip = next(a["address"] for a in node["status"]["addresses"] if a["type"] == "InternalIP")
    # The node address is in the global table; Service addresses are in the cluster VRF.
    primary = ensure("ipam/ip-addresses", {"address": f"{node_ip}/32", "vrf_id": "null"}, {
        "address": f"{node_ip}/32", "status": "active", "tenant": team, "dns_name": name, "description": "Node",
        "assigned_object_type": "virtualization.vminterface", "assigned_object_id": interface,
    })
    # The address must be on the interface before it can be the primary one of the node.
    if plain(find("virtualization/virtual-machines", id=vm)[0]["primary_ip4"]) != primary:
        netbox("PATCH", f"virtualization/virtual-machines/{vm}/", {"primary_ip4": primary})

    vrf = ensure("ipam/vrfs", {"name": "microshift"}, {
        "name": "microshift", "tenant": team, "enforce_unique": True, "description": "Addresses that exist only inside the cluster",
    })
    networks = [(cidr, "Pods") for cidr in node["spec"].get("podCIDRs", [])]
    networks += [(cidr, "Services") for item in oc("get", "servicecidrs")["items"] for cidr in item["spec"]["cidrs"]]
    for cidr, role in networks:
        ensure("ipam/prefixes", {"prefix": cidr, "vrf_id": vrf}, {
            "prefix": cidr, "vrf": vrf, "status": "active", "role": named("ipam/roles", role), "tenant": team,
            "scope_type": "dcim.site", "scope_id": site, "description": f"{role} network of the cluster",
        })
    return cluster, vm, vrf


def record_services(vm, vrf):
    """One tenant per namespace that has a Service, and every Service that has a ClusterIP, with its ports, image and Route."""
    pods = oc("get", "pods", "-A")["items"]
    routes = {(r["metadata"]["namespace"], r["spec"]["to"]["name"]): r["spec"]["host"] for r in oc("get", "routes", "-A")["items"]}
    group = named("tenancy/tenant-groups", "Namespaces", description="One tenant per namespace that has a Service")
    tenants = {}
    for service in oc("get", "services", "-A")["items"]:
        namespace, name = service["metadata"]["namespace"], service["metadata"]["name"]
        cluster_ip = service["spec"].get("clusterIP")
        if cluster_ip in (None, "", "None"):
            continue
        if namespace not in tenants:
            tenants[namespace] = named("tenancy/tenants", namespace, group=group, description=f"Namespace {namespace}")
        # The name a browser can open, when a Route gives one; otherwise the name inside the cluster.
        route = routes.get((namespace, name))
        ip = ensure("ipam/ip-addresses", {"address": f"{cluster_ip}/32", "vrf_id": vrf}, {
            "address": f"{cluster_ip}/32", "vrf": vrf, "status": "active", "tenant": tenants[namespace],
            "dns_name": route or f"{name}.{namespace}.svc.cluster.local", "description": f"Service {namespace}/{name}",
        })
        selector = service["spec"].get("selector") or {}
        images = sorted({
            container["image"]
            for pod in pods
            if selector and pod["metadata"]["namespace"] == namespace and selector.items() <= pod["metadata"].get("labels", {}).items()
            for container in pod["spec"]["containers"]
        })
        for protocol in sorted({port.get("protocol", "TCP") for port in service["spec"].get("ports", [])}):
            ensure("ipam/services", {"name": f"{namespace}/{name}", "virtual_machine_id": vm, "protocol": protocol.lower()}, {
                "name": f"{namespace}/{name}", "protocol": protocol.lower(), "ipaddresses": [ip],
                "ports": sorted(port["port"] for port in service["spec"]["ports"] if port.get("protocol", "TCP") == protocol),
                "parent_object_type": "virtualization.virtualmachine", "parent_object_id": vm,
                # NetBox accepts at most 200 characters in a description.
                "description": ", ".join(short(image) for image in images)[:200],
                "custom_fields": {"route_url": f"https://{route}" if route else None, "image": ", ".join(images) or None,
                                  "namespace": tenants[namespace]},
            }, is_exposed=bool(route))


def open_home_page():
    """NetBox creates the dashboard of a user at the first visit of the home page, and its API cannot: log in once."""
    site = API[: -len("api/")]
    browser = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(), urllib.request.HTTPSHandler(context=TLS))
    try:
        page = browser.open(site + "login/", timeout=30).read().decode()
        form = {
            "csrfmiddlewaretoken": re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', page).group(1),
            "username": secret["username"],
            "password": secret["password"],
            "next": "/",
        }
        browser.open(urllib.request.Request(site + "login/", data=urllib.parse.urlencode(form).encode(), headers={"Referer": site + "login/"}), timeout=30)
    except (OSError, AttributeError) as error:
        sys.exit(f"NetBox did not open the home page of {secret['username']}, which creates its dashboard: {error}")


def set_dashboard(cluster, vm, vrf):
    """The home page of the admin user: what the cluster is, what it exposes, what runs."""
    note = ("This NetBox records the cluster it runs on: `make inventory` writes its node, networks and Services.\n\n"
            f"- [The cluster](/virtualization/clusters/{cluster}/) and [its node](/virtualization/virtual-machines/{vm}/)\n"
            "- [What is exposed](/ipam/services/?tag=exposed)\n- [The namespaces](/tenancy/tenants/)\n"
            f"- [The cluster networks](/ipam/prefixes/?vrf_id={vrf})")
    counted = ["virtualization.cluster", "virtualization.virtualmachine", "tenancy.tenant", "ipam.service", "ipam.prefix", "ipam.ipaddress"]
    # x, y, width, height, class, title, colour, configuration
    widgets = [
        (0, 0, 4, 3, "NoteWidget", "MicroShift lab", "blue", {"content": note}),
        (4, 0, 4, 3, "ObjectCountsWidget", "In the cluster", None, {"models": counted}),
        (8, 0, 4, 3, "ObjectListWidget", "Exposed by a Route", "orange", {"model": "ipam.service", "page_size": 5, "url_params": {"tag": "exposed"}}),
        (0, 3, 8, 9, "ObjectListWidget", "Services and the images of their pods", "teal", {"model": "ipam.service", "page_size": 25}),
        (8, 3, 4, 9, "ObjectListWidget", "Change log", None, {"model": "core.objectchange", "page_size": 10}),
    ]
    # Fixed ids: the dashboard compares equal to the one NetBox has, so a second run changes nothing.
    numbered = [(f"11111111-0000-4000-8000-00000000000{number}", widget) for number, widget in enumerate(widgets, 1)]
    dashboard = {
        "layout": [{"id": uid, "x": x, "y": y, "w": w, "h": h} for uid, (x, y, w, h, *_) in numbered],
        "config": {uid: {"class": f"extras.{kind}", "title": title, "color": colour, "config": config}
                   for uid, (*_, kind, title, colour, config) in numbered},
    }
    current = netbox("GET", "extras/dashboard/")
    if current.get("layout") is None:
        open_home_page()
        if netbox("GET", "extras/dashboard/").get("layout") is None:
            sys.exit(f"NetBox has no dashboard for {secret['username']} after the login: check username and password in netbox-secrets")
    if current != dashboard:
        netbox("PUT", "extras/dashboard/", dashboard)


def delete_stale():
    """Delete what carries the tag and was not seen in this run: it is gone from the cluster."""
    for path, ids in seen.items():
        for stale in find(path, tag=TAG):
            if stale["id"] not in ids:
                netbox("DELETE", f"{path}/{stale['id']}/")
                counts["deleted"] += 1


def main():
    namespace = f"netbox-{sys.argv[1] if len(sys.argv) > 1 else 'dev'}"
    connect(namespace)
    set_up()
    cluster, vm, vrf = record_cluster()
    record_services(vm, vrf)
    set_dashboard(cluster, vm, vrf)
    delete_stale()
    print(f"{namespace}: " + ", ".join(f"{number} {what}" for what, number in counts.items()))


if __name__ == "__main__":
    main()
