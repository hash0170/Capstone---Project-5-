import os
import subprocess
import requests
from langchain_core.tools import tool


PROMETHEUS_URL = "http://localhost:9090"
RESTART_MODE = "docker"

SSH_HOST = "JIBRIL_VM_ADDRESS"
SSH_USER = "aiagent"
SSH_KEY = "~/.ssh/id_ed25519"

ALLOWED_SERVICES = {
    "nginx": {"docker": "test-nginx", "systemd": "nginx"},
    "dns": {"docker": "test-dns", "systemd": "named"},
    "postgresql": {"docker": "test-postgres", "systemd": "postgresql"}
}

SERVICE_TARGETS = {
    "nginx": "http://nginx:80",
    "dns": "dns:53",
    "postgresql": "postgres:5432"
}


def query_prometheus(promql):
    response = requests.get(
        f"{PROMETHEUS_URL}/api/v1/query",
        params={"query": promql}, timeout=5
    )
    response.raise_for_status()
    return response.json()["data"]["result"]


def first_value(results):
    return float(results[0]["value"][1]) if results else None


def build_command(service, action):
    if RESTART_MODE == "docker":
        name = ALLOWED_SERVICES[service]["docker"]
        if action == "restart":
            return ["docker", "restart", name]
        return ["docker", "logs", "--tail", "20", name]

    name = ALLOWED_SERVICES[service]["systemd"]

    if action == "restart":
        command = ["sudo", "systemctl", "restart", name]
    else:
        command = ["sudo", "journalctl", "-u", name, "-n", "20", "--no-pager"]

    if RESTART_MODE == "systemd":
        return command

    return [
        "ssh", "-i", os.path.expanduser(SSH_KEY),
        "-o", "BatchMode=yes",
        "-o", "ConnectTimeout=5",
        f"{SSH_USER}@{SSH_HOST}"
    ] + command


@tool
def get_active_alerts() -> str:
    """List the alerts that are firing right now in Prometheus."""
    try:
        results = query_prometheus('ALERTS{alertstate="firing"}')
    except requests.RequestException as error:
        return f"Could not reach Prometheus: {error}"

    if not results:
        return "No alerts are firing."

    lines = []
    for item in results:
        labels = item["metric"]
        name = labels.get("alertname", "unknown")
        target = labels.get("instance", labels.get("job", "unknown"))
        severity = labels.get("severity", "unknown")
        lines.append(f"- {name} on {target} (severity: {severity})")

    return "Firing alerts:\n" + "\n".join(lines)


@tool
def check_service(service: str) -> str:
    """Check if a managed service is up and how long it takes to answer.
    Valid services: nginx, dns, postgresql."""
    service = service.lower().strip()

    if service not in SERVICE_TARGETS:
        return f"Unknown service '{service}'. Known services: {', '.join(SERVICE_TARGETS)}"

    try:
        target = SERVICE_TARGETS[service]
        up = first_value(query_prometheus(f'probe_success{{instance="{target}"}}'))
        seconds = first_value(query_prometheus(f'probe_duration_seconds{{instance="{target}"}}'))
    except requests.RequestException as error:
        return f"Could not reach Prometheus: {error}"

    if up is None:
        return f"No data for {service} yet."

    status = "UP" if up == 1 else "DOWN"

    if seconds is None:
        return f"{service} is {status}."

    return f"{service} is {status}, response time {seconds * 1000:.0f} ms."


@tool
def get_host_health() -> str:
    """Get CPU usage, memory usage and incoming network traffic of the host."""
    try:
        cpu = first_value(query_prometheus(
            '100 - (avg(rate(node_cpu_seconds_total{mode="idle"}[1m])) * 100)'
        ))
        memory = first_value(query_prometheus(
            "(1 - node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes) * 100"
        ))
        network = first_value(query_prometheus(
            'sum(rate(node_network_receive_bytes_total{device!="lo"}[1m]))'
        ))
    except requests.RequestException as error:
        return f"Could not reach Prometheus: {error}"

    parts = []

    if cpu is not None:
        parts.append(f"CPU {cpu:.1f}%")
    if memory is not None:
        parts.append(f"memory {memory:.1f}%")
    if network is not None:
        parts.append(f"network in {network / 1024:.1f} KB/s")

    if not parts:
        return "No host data yet."

    return "Host health: " + ", ".join(parts)


@tool
def get_service_logs(service: str) -> str:
    """Read the last 20 log lines of a managed service to find why it failed.
    Valid services: nginx, dns, postgresql."""
    service = service.lower().strip()

    if service not in ALLOWED_SERVICES:
        return f"Unknown service '{service}'. Known services: {', '.join(ALLOWED_SERVICES)}"

    try:
        result = subprocess.run(
            build_command(service, "logs"),
            capture_output=True, text=True, timeout=15
        )
    except (subprocess.TimeoutExpired, FileNotFoundError) as error:
        return f"Could not read logs for {service}: {error}"

    output = (result.stdout + result.stderr).strip()

    if not output:
        return f"No recent logs for {service}."

    return f"Last log lines for {service}:\n{output[-2000:]}"


READ_ONLY_TOOLS = [
    get_active_alerts,
    check_service,
    get_host_health,
    get_service_logs
]


def restart_service(service):
    service = service.lower().strip()

    if service not in ALLOWED_SERVICES:
        return f"Refused: '{service}' is not on the approved list."

    try:
        result = subprocess.run(
            build_command(service, "restart"),
            capture_output=True, text=True, timeout=30
        )
    except (subprocess.TimeoutExpired, FileNotFoundError) as error:
        return f"Restart failed: {error}"

    if result.returncode == 0:
        return f"Restarted {service}."

    return f"Restart failed: {result.stderr.strip()}"