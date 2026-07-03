# Deploying Anaxion Behind Cloudflare

This guide explains how to properly deploy the Anaxion AI Governance Gateway behind Cloudflare using Cloudflare Tunnels (recommended) or a standard reverse proxy setup.

## Why This Setup?

Anaxion leverages websockets (via Flask-SocketIO) for real-time visualization of the AI governance pipeline. When deploying behind Cloudflare, you must ensure that:
1. **WebSockets are enabled** in your Cloudflare network settings.
2. The application respects the `X-Forwarded-For` and `X-Forwarded-Proto` headers provided by Cloudflare so it knows the real IP address of the client and whether the connection is secure (HTTPS).

We have already configured `werkzeug.middleware.proxy_fix.ProxyFix` in `app.py`, meaning the backend is **100% Cloudflare-ready out of the box**.

---

## Method A: Cloudflare Tunnels (Zero Trust) - Recommended

Cloudflare Tunnels (cloudflared) allow you to securely expose your local web server to the internet without opening any inbound ports on your firewall.

### 1. Start the Anaxion Production Server
First, ensure Anaxion is running on your server on port `5000` using the production Waitress server.

```bash
# macOS / Linux
./venv/bin/python run_prod.py

# Windows
.\venv\Scripts\python.exe run_prod.py
```

### 2. Install Cloudflared
Install the `cloudflared` daemon on your server.
* **Ubuntu/Debian:** `wget -q https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64.deb && dpkg -i cloudflared-linux-amd64.deb`
* **macOS:** `brew install cloudflared`
* **Windows:** Download the `.exe` from the Cloudflare dashboard.

### 3. Create the Tunnel
1. Log into your Cloudflare Zero Trust Dashboard.
2. Go to **Access > Tunnels** and click **Create a tunnel**.
3. Name your tunnel (e.g., `anaxion-gateway`).
4. Follow the instructions to run the connector on your server (it will give you a specific token command to run).
5. In the **Public Hostname** tab, route your domain (e.g., `ai.yourdomain.com`) to:
   - **Service Type**: `HTTP`
   - **URL**: `localhost:5000`

### 4. Enable WebSockets
1. Go to your Cloudflare Dashboard (the main dashboard, not Zero Trust).
2. Select your domain.
3. Go to **Network** on the left sidebar.
4. Ensure **WebSockets** is toggled **ON**.

You are done! Anaxion is now securely exposed to the internet.

---

## Method B: Traditional Reverse Proxy (Nginx + Cloudflare DNS)

If you are hosting on a VPS (like DigitalOcean, AWS EC2) and pointing a Cloudflare proxied DNS record (orange cloud) to your server's IP, use this method.

### 1. Start Anaxion
```bash
./venv/bin/python run_prod.py
```
*(You should run this inside a `tmux` session, or create a `systemd` service for it).*

### 2. Configure Nginx
Install Nginx and configure it to reverse-proxy traffic to port `5000` and upgrade websocket connections.

Create a file at `/etc/nginx/sites-available/anaxion`:

```nginx
server {
    listen 80;
    server_name yourdomain.com;

    location / {
        proxy_pass http://127.0.0.1:5000;
        
        # Standard Proxy Headers
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }

    # Specifically for Socket.IO paths
    location /socket.io {
        proxy_pass http://127.0.0.1:5000/socket.io;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "Upgrade";
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    }
}
```

Enable it and restart Nginx:
```bash
sudo ln -s /etc/nginx/sites-available/anaxion /etc/nginx/sites-enabled/
sudo systemctl restart nginx
```

### 3. Cloudflare SSL/TLS Settings
1. In Cloudflare, go to **SSL/TLS**.
2. Set your encryption mode to **Flexible** (if Nginx isn't using an SSL cert locally) or **Full** (if you installed a self-signed or Let's Encrypt cert on Nginx).
3. Under **Network**, ensure **WebSockets** is toggled **ON**.

Your deployment is complete!
