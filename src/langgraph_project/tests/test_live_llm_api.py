from __future__ import annotations

import json
import uuid
from langchain_core.messages import HumanMessage
from langchain_core.tools import tool

from langgraph_project.connectors.config import APIConfig
from langgraph_project.connectors.manager import APIManager
from langgraph_project.connectors.registry import APIRegistry
from langgraph_project.graph.builder import build_agent_graph
from langgraph_project.graph.llm import get_local_chat_model

# 1. Initialize real connector to live Open-Meteo server
weather_config = APIConfig(
    name="open-meteo",
    base_url="https://api.open-meteo.com",
    timeout=10.0,
)
registry = APIRegistry([weather_config])
api_manager = APIManager(registry)

COORDINATES = {
    "ahvaz": (31.3183, 48.6706),
    "tehran": (35.6892, 51.3890),
    "isfahan": (32.6546, 51.6680),
    "shiraz": (29.5918, 52.5837),
    "tabriz": (38.0800, 46.2919),
}


# 2. Define real tool connecting to live external internet API
@tool
def get_live_weather(city: str) -> str:
    """Fetch real-time live weather for a city via direct internet connection.
    
    Input must be a recognized city name (e.g., Ahvaz, Tehran, Isfahan, Shiraz).
    """
    city_normalized = city.strip().lower()
    lat, lon = COORDINATES.get(city_normalized, (31.3183, 48.6706))  # Default to Ahvaz

    result = api_manager.fetch(
        "open-meteo",
        "/v1/forecast",
        params={
            "latitude": lat,
            "longitude": lon,
            "current_weather": "true",
        },
    )

    if result.status == "success" and result.data:
        current = result.data.get("current_weather", {})
        return json.dumps(
            {
                "city": city,
                "latitude": lat,
                "longitude": lon,
                "temperature_celsius": current.get("temperature"),
                "wind_speed_kmh": current.get("windspeed"),
                "weather_code": current.get("weathercode"),
                "is_day": current.get("is_day"),
                "live_source": "https://api.open-meteo.com",
            },
            ensure_ascii=False,
        )

    error_msg = result.error.message if result.error else "Unknown error"
    return json.dumps({"error": error_msg}, ensure_ascii=False)


def run_live_test(prompt: str = "What is the current temperature in Ahvaz and what is the wind speed?"):
    workspace_id = uuid.uuid4()
    model = get_local_chat_model()
    tools = [get_live_weather]

    graph = build_agent_graph(model, tools)

    initial_state = {
        "messages": [HumanMessage(content=prompt)],
        "workspace_id": workspace_id,
    }

    print("\n" + "=" * 65)
    print("🌐 [Live Test: Real internet connection via local LM Studio model]")
    print(f"📥 User query: {prompt}")
    print("=" * 65)

    try:
        final_state = graph.invoke(initial_state)
    except Exception as exc:
        print(f"\n⚠️ Execution error: {exc}")
        return None

    print("\n📋 [ReAct cycle trace with live data from internet]:")
    for i, msg in enumerate(final_state["messages"], start=1):
        msg_type = msg.__class__.__name__
        print(f"\n--- Step {i} ({msg_type}) ---")
        if hasattr(msg, "tool_calls") and msg.tool_calls:
            print("🔧 Agent requested tool execution:")
            for tc in msg.tool_calls:
                print(f"   Tool name: {tc['name']}")
                print(f"   Extracted argument: {tc['args']}")
        elif msg_type == "ToolMessage":
            print(f"🌍 Live data received from internet:\n   {msg.content}")
        else:
            print(f"💬 Agent final reasoning output:\n   {msg.content}")

    return final_state


if __name__ == "__main__":
    try:
        run_live_test()
    finally:
        api_manager.close()
