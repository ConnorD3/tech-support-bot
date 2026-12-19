document.addEventListener("DOMContentLoaded", () => {
    const container = document.getElementById("chat-section");
    if (!container) return;

    // 1. Inject the live feed, input form, and End Chat button into the target HTML section
    container.innerHTML = `
        <div id="chat-feed" style="height: 350px; overflow-y: auto; border: 1px solid #ccc; padding: 12px; margin-bottom: 10px; font-family: sans-serif;"></div>
        <form id="chat-form" style="display: flex; gap: 8px;">
            <input id="chat-input" type="text" placeholder="Connecting..." disabled style="flex: 1; padding: 8px;" required />
            <button id="chat-send" type="submit" disabled style="padding: 8px 16px;">Send</button>
            <button id="chat-end" type="button" disabled style="padding: 8px 16px; background-color: #d9534f; color: white; border: none; cursor: pointer;">End Chat</button>
        </form>
    `;

    const feed = document.getElementById("chat-feed");
    const form = document.getElementById("chat-form");
    const input = document.getElementById("chat-input");
    const sendBtn = document.getElementById("chat-send");
    const endBtn = document.getElementById("chat-end");

    // 2. Open WebSocket connection (automatically uses wss:// on HTTPS, ws:// locally)
    const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
    const socket = new WebSocket(`${protocol}//${window.location.host}/ws/chat`);

    let activeBotBubble = null;

    function addMessage(sender, text = "") {
        const msgDiv = document.createElement("div");
        msgDiv.style.marginBottom = "10px";
        msgDiv.innerHTML = `<strong>${sender}:</strong> <span></span>`;
        const textSpan = msgDiv.querySelector("span");
        textSpan.textContent = text;
        feed.appendChild(msgDiv);
        feed.scrollTop = feed.scrollHeight;
        return textSpan;
    }

    // 3. Socket lifecycle events
    socket.onopen = () => {
        input.disabled = false;
        sendBtn.disabled = false;
        endBtn.disabled = false;
        input.placeholder = "Type a message...";
        input.focus();
    };

    socket.onmessage = (event) => {
        const data = JSON.parse(event.data);

        if (data.type === "delta") {
            if (!activeBotBubble) {
                activeBotBubble = addMessage("Support-Bot");
            }
            activeBotBubble.textContent += data.text;
            feed.scrollTop = feed.scrollHeight;
        } else if (data.type === "done") {
            activeBotBubble = null;
            input.disabled = false;
            sendBtn.disabled = false;
            input.focus();
        } else if (data.type === "error") {
            addMessage("Error", data.message);
            activeBotBubble = null;
            input.disabled = false;
            sendBtn.disabled = false;
        }
    };

    socket.onclose = () => {
        input.disabled = true;
        sendBtn.disabled = true;
        endBtn.disabled = true;
        endBtn.textContent = "Chat Ended";
        endBtn.style.backgroundColor = "#6c757d";
        endBtn.style.cursor = "default";
        input.placeholder = "Session disconnected. Refresh to start a new chat.";
    };

    // 4. Send user message on form submit
    form.addEventListener("submit", (e) => {
        e.preventDefault();
        const text = input.value.trim();
        if (!text || socket.readyState !== WebSocket.OPEN) return;

        addMessage("You", text);
        socket.send(text);

        input.value = "";
        input.disabled = true;
        sendBtn.disabled = true;
    });

    // 5. Close WebSocket connection when End Chat is clicked
    endBtn.addEventListener("click", () => {
        if (socket.readyState === WebSocket.OPEN) {
            socket.close(1000, "User ended chat");
            addMessage("System", "Chat ended. Transcript saved.");
        }
    });
});
