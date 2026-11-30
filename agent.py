import time

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_ollama import ChatOllama
from langgraph.graph import StateGraph, START, END, MessagesState
from langgraph.prebuilt import ToolNode, tools_condition

from tools import (
    ALLOWED_SERVICES,
    READ_ONLY_TOOLS,
    get_active_alerts,
    check_service,
    restart_service
)


# Settings
MODEL = "llama3.2"
CHECK_EVERY = 15
WAIT_AFTER_FIX = 15


# Tell the AI what to do
AI_RULES = """
You help check a small network.

Prometheus gives you information about the network.

Your job:
1. Check the alerts.
2. Check if the service is working.
3. Check CPU, memory and network usage.
4. Read the service logs to see why it failed.
5. Find the possible problem.
6. Suggest one fix.


Rules:
- Only use information from the tools.
- Do not guess.
- You can suggest restarting an allowed service.
- If no restart is needed, suggest no action.
- You cannot restart anything yourself.
- A person must say yes before restarting.

Allowed services: {services}
""".format(services=", ".join(ALLOWED_SERVICES))


# Start the AI
ai = ChatOllama(model=MODEL, temperature=0)

# Give the AI tools to read data
ai_tools = ai.bind_tools(READ_ONLY_TOOLS)


# Save information between steps
class State(MessagesState):
    alerts: str
    action: str | None
    approved: bool
    result: str


# Step 1: Check for alerts
def detect(state):

    alerts = get_active_alerts.invoke({})

    print("\n[DETECT]", alerts)

    messages = [
        SystemMessage(content=AI_RULES),
        HumanMessage(content=f"{alerts}\nCheck the problem using your tools.")
    ]

    return {"alerts": alerts, "messages": messages}


# Go to the next step if there is an alert
def after_detect(state):

    if state["alerts"].startswith("Firing alerts:"):
        return "investigate"

    return END


# Step 2: Get more information
def investigate(state):

    answer = ai_tools.invoke(state["messages"])

    for call in answer.tool_calls:
        print("[INVESTIGATE] Using:", call["name"])

    return {"messages": [answer]}


# Step 3: Find the problem
def diagnose(state):

    question = HumanMessage(content="""
Give your answer like this:

CAUSE: What is the problem?
EVIDENCE: What did the tools show?
ACTION: restart <service> OR none
""")

    answer = ai.invoke(state["messages"] + [question])

    print("\n[DIAGNOSE]")
    print(answer.content)

    # Find the service the AI wants to restart
    action = None

    for line in str(answer.content).lower().splitlines():

        line = line.strip()

        if line.startswith("action: restart "):

            name = line.split("restart ", 1)[1].strip().split()[0]

            if name in ALLOWED_SERVICES:
                action = name

    return {"messages": [question, answer], "action": action}


# Step 4: Ask a person to approve
def decide(state):

    if state["action"] is None:
        print("[DECIDE] No restart suggested.")
        return {"approved": False}

    answer = input(
        f"[DECIDE] Restart {state['action']}? (y/n): "
    )

    approved = answer.strip().lower() == "y"

    if not approved:
        print("[DECIDE] Restart rejected.")

    return {"approved": approved}


# Check if the person said yes
def after_decide(state):

    if state["approved"]:
        return "remediate"

    return END


# Step 5: Restart the service
def remediate(state):

    result = restart_service(state["action"])

    print("[REMEDIATE]", result)

    return {"result": result}


# Step 6: Check if the service works again
def verify(state):

    print("[VERIFY] Waiting before checking...")

    time.sleep(WAIT_AFTER_FIX)

    status = check_service.invoke({
        "service": state["action"]
    })

    print("[VERIFY]", status)

    if "DOWN" in status:
        print("[VERIFY] Service is still down.")

    return {"result": status}


# Create the workflow
graph = StateGraph(State)

# Add the steps
graph.add_node("detect", detect)
graph.add_node("investigate", investigate)
graph.add_node("tools", ToolNode(READ_ONLY_TOOLS))
graph.add_node("diagnose", diagnose)
graph.add_node("decide", decide)
graph.add_node("remediate", remediate)
graph.add_node("verify", verify)


# Connect the steps
graph.add_edge(START, "detect")

graph.add_conditional_edges("detect", after_detect)

graph.add_conditional_edges(
    "investigate",
    tools_condition,
    {"tools": "tools", END: "diagnose"}
)

graph.add_edge("tools", "investigate")
graph.add_edge("diagnose", "decide")

graph.add_conditional_edges("decide", after_decide)

graph.add_edge("remediate", "verify")
graph.add_edge("verify", END)


# Make the agent ready
agent = graph.compile()


# Run the agent
def main():

    print("AI Agent started.")
    print("Press Ctrl+C to stop.\n")

    while True:

        # Start with empty information
        start_state = {
            "messages": [],
            "alerts": "",
            "action": None,
            "approved": False,
            "result": ""
        }

        # Run the steps
        result = agent.invoke(
            start_state,
            config={"recursion_limit": 20}
        )

        # Show if everything is working
        if result["alerts"].startswith("No alerts"):
            print("[MONITOR] All healthy.")

        elif not result["alerts"].startswith("Firing alerts:"):
            print("[MONITOR] Could not check alerts. Check Prometheus.")

        # Wait before checking again
        time.sleep(CHECK_EVERY)


# Start the program
if __name__ == "__main__":

    try:
        main()

    except KeyboardInterrupt:
        print("\nAgent stopped.")
