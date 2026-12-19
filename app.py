import json
import os
import traceback
import uuid
from datetime import datetime, timezone
from flask import Flask, send_from_directory
from flask_sock import Sock
from simple_websocket import ConnectionClosed
from websocket import create_connection, WebSocketConnectionClosedException
from flask_cors import CORS
from dotenv import load_dotenv
from azure.storage.blob import BlobServiceClient

load_dotenv()

RESOURCE_NAME = os.environ["RESOURCE_NAME"]
API_KEY = os.environ["PROJECT_API_KEY"]
DEPLOYMENT = os.environ.get("BOT_DEPLOYMENT")
SYSTEM_PROMPT = os.environ.get(
    "SYSTEM_PROMPT",
    "You are a virtual assistant helping customers with tech support problems."
)
FOUNDRY_WS_URL = f"wss://{RESOURCE_NAME}.openai.azure.com/openai/v1/responses"

AZURE_CONN_STR = os.environ["AZURE_STORAGE_CONNECTION_STRING"]
CONTAINER_NAME = os.environ.get("AZURE_STORAGE_CONTAINER_NAME", "chat-transcripts")
blob_service_client = BlobServiceClient.from_connection_string(AZURE_CONN_STR)

app = Flask(__name__)
sock = Sock(app)
CORS(app)


def upload_transcript_to_azure(session_id: str, transcript_lines: list[str]):
    """Compiles transcript lines and uploads them as a .txt blob to Azure."""
    print(f"[{session_id}] Socket closed. Lines captured: {len(transcript_lines)}", flush=True)

    if not transcript_lines:
        print(f"[{session_id}] Skipping upload because transcript is empty.", flush=True)
        return

    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    blob_name = f"chat_{timestamp}_{session_id}.txt"
    file_content = "\n".join(transcript_lines)

    try:
        container_client = blob_service_client.get_container_client(CONTAINER_NAME)
        if not container_client.exists():
            print(f"[{session_id}] Creating container '{CONTAINER_NAME}'...", flush=True)
            container_client.create_container()

        blob_client = container_client.get_blob_client(blob_name)
        blob_client.upload_blob(file_content, overwrite=True)
        print(f"[{session_id}] SUCCESS: Uploaded '{blob_name}' to '{CONTAINER_NAME}'.", flush=True)
    except Exception as e:
        print(f"[{session_id}] AZURE UPLOAD ERROR: {e}", flush=True)
        traceback.print_exc()


@app.route("/")
def index():
    return send_from_directory("static", "index.html")


@sock.route("/ws/chat")
def chat_bridge(browser_ws):
    session_id = str(uuid.uuid4())
    transcript_log = []
    print(f"[{session_id}] Client connected.", flush=True)

    upstream = create_connection(
        FOUNDRY_WS_URL,
        header=[f"Authorization: Bearer {API_KEY}"],
    )
    last_response_id = None

    try:
        while True:
            user_text = browser_ws.receive()
            if user_text is None:
                break

            print(f"[{session_id}] Received user message.", flush=True)
            transcript_log.append(f"User: {user_text}")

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

            assistant_reply_chunks = []

            while True:
                raw_event = upstream.recv()
                if not raw_event:
                    return
                event = json.loads(raw_event)
                event_type = event.get("type")

                if event_type == "response.output_text.delta":
                    delta_text = event.get("delta", "")
                    assistant_reply_chunks.append(delta_text)
                    browser_ws.send(json.dumps({
                        "type": "delta",
                        "text": delta_text,
                    }))
                elif event_type == "response.completed":
                    last_response_id = event["response"]["id"]
                    browser_ws.send(json.dumps({"type": "done"}))

                    full_reply = "".join(assistant_reply_chunks)
                    transcript_log.append(f"Assistant: {full_reply}\n")
                    break
                elif event_type == "error":
                    err_msg = event.get("error", {}).get("message", "Model error")
                    transcript_log.append(f"[Error]: {err_msg}\n")
                    browser_ws.send(json.dumps({"type": "error", "message": err_msg}))
                    break

    except (ConnectionClosed, WebSocketConnectionClosedException):
        print(f"[{session_id}] WebSocket closed cleanly.", flush=True)
    except Exception as e:
        print(f"[{session_id}] Unexpected error in chat loop: {e}", flush=True)
        traceback.print_exc()
    finally:
        try:
            upstream.close()
        except Exception:
            pass
        upload_transcript_to_azure(session_id, transcript_log)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8000))
    app.run(host="0.0.0.0", port=port, debug=True, use_reloader=False)
