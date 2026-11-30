# Capstone Group 11 - AI Agent for Network Monitoring

This project uses Prometheus to monitor services and an AI agent to help fix problems.

When Prometheus finds a problem, the agent checks what happened and suggests a fix.

The agent uses Llama 3.2 with Ollama and LangGraph.

Before restarting anything, the agent asks for permission.

**Flow:** Detect -> Investigate -> Diagnose -> Decide -> Remediate -> Verify

## Files

- `agent.py` - Runs the AI agent using LangGraph.
- `tools.py` - Tools for checking Prometheus, reading logs, and restarting services.
- `monitoring-stack/`
  - `docker-compose.yml` - Starts the monitoring containers and test services.
  - `prometheus/` - Prometheus settings and alert rules.
  - `blackbox/` - Checks HTTP, DNS, and TCP services.
  - `alertmanager/` - Alertmanager settings.
  - `dns/` - CoreDNS settings for the test DNS server.

The monitoring stack includes Prometheus, Node Exporter, Blackbox Exporter, Alertmanager, Grafana, Nginx, CoreDNS, and PostgreSQL.

## Requirements

- Ubuntu 24.04 or macOS for testing
- Around 8 GB RAM
- Docker
- Ollama with Llama 3.2
- Python 3

## Setup (Ubuntu VM)

**1. Install Docker and other tools:**
```
sudo apt update
sudo apt install -y docker.io docker-compose-v2 python3-venv git
sudo usermod -aG docker $USER
```
Log out and log back in.

**2. Install Ollama and Llama 3.2:**
```
curl -fsSL https://ollama.com/install.sh | sh
ollama pull llama3.2
```

**3. Download the project:**
```
git clone https://github.com/hash0170/Capstone---Project-5-.git
cd Capstone---Project-5-
```

**4. Start the monitoring stack:**
```
cd monitoring-stack
docker compose up -d
cd ..
```

**5. Install the Python libraries:**
```
python3 -m venv venv
source venv/bin/activate
pip install langgraph langchain-ollama requests
```

**6. Run the agent:**
```
python3 agent.py
```
If everything works, it should print "All healthy" every 15 seconds.

## Check If Everything Works

**Prometheus:** http://localhost:9090
Go to Status -> Target health. All 4 targets should be UP.

**Alerts:** http://localhost:9090/alerts
There should be 6 alert rules.

**Grafana:** http://localhost:3000
Username: `admin` / Password: `admin`

## Demo

Keep the agent running. Open another terminal and stop Nginx:
```
docker stop test-nginx
```
Prometheus detects that Nginx is down. The agent checks the problem and asks:
```
Restart nginx? (y/n)
```
Type `y` to restart Nginx. The agent then checks if Nginx is running again.

You can also test these services: `test-dns`, `test-postgres`

## Settings (tools.py)

- **`PROMETHEUS_URL`** - The Prometheus address. Default: `http://localhost:9090`
- **`RESTART_MODE`** - Chooses how services are restarted:
  - `docker` = Docker containers
  - `systemd` = Services on the same machine
  - `ssh` = Services on another VM
- **`SSH_HOST`, `SSH_USER`, `SSH_KEY`** - Used when restarting services through SSH.
- **`ALLOWED_SERVICES`** - List of services the agent is allowed to restart.
- **`SERVICE_TARGETS`** - Tells the agent how to check each service in Prometheus.

## Safety

- The agent can check alerts, service status, and logs.
- It cannot restart a service without permission.
- A person must type `y` before the restart happens.
- Only services in `ALLOWED_SERVICES` can be restarted.

## Stop Everything
```
cd monitoring-stack
docker compose down
```