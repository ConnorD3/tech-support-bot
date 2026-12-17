import json
import os
from flask import Flask, send_from_directory
from flask_sock import Sock
from websocket import create_connection, WebSocketConnectionClosedException
from flask_cors import CORS
from dotenv import load_dotenv

load_dotenv()

RESOURCE_NAME = os.environ["RESOURCE_NAME"]
API_KEY = os.environ["PROJECT_API_KEY"]
DEPLOYMENT = os.environ.get("BOT_DEPLOYMENT")
SYSTEM_PROMPT = os.environ.get("SYSTEM_PROMPT", "You are a virtual assistant helping customers with tech support problems.")

FOUNDRY_WS_URL = f"wss://{RESOURCE_NAME}.openai.azure.com/openai/v1/responses"

app = Flask(__name__)
sock = Sock(app)
CORS(app)

@app.route("/")
def index():
    return send_from_directory("static", "index.html")


@sock.route("/ws/chat")
def chat_bridge(browser_ws):
    upstream = create_connection(
        FOUNDRY_WS_URL,
        header=[f"Authorization: Bearer {API_KEY}"],
    )
    last_response_id = None

    try:
        while True:
            user_text = browser_ws.receive()
            if user_text is None:
                break  # Browser disconnected

            payload = {
                "type": "response.create",
                "model": DEPLOYMENT,
                "store": False,
                "input": [
                    {
                        "type": "message",
                        "role": "user",
                        "content": [{"type": "input_text", "text": user_text}],
                    }
                ],
            }

            if last_response_id:
                payload["previous_response_id"] = last_response_id
            else:
                payload["instructions"] = SYSTEM_PROMPT

            upstream.send(json.dumps(payload))

            # Stream events from Foundry back to the browser until turn completes
            while True:
                raw_event = upstream.recv()
                if not raw_event:
                    return

                event = json.loads(raw_event)
                event_type = event.get("type")

                if event_type == "response.output_text.delta":
                    browser_ws.send(json.dumps({
                        "type": "delta",
                        "text": event.get("delta", ""),
                    }))

                elif event_type == "response.completed":
                    last_response_id = event["response"]["id"]
                    browser_ws.send(json.dumps({"type": "done"}))
                    break

                elif event_type == "error":
                    err_msg = event.get("error", {}).get("message", "Model error")
                    browser_ws.send(json.dumps({"type": "error", "message": err_msg}))
                    break

    except WebSocketConnectionClosedException:
        pass
    finally:
        upstream.close()


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
