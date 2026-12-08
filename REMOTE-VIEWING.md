# Remote viewing for friends (Jellyfin app over HTTPS)

Friends install the **Jellyfin app on their TV**, sign in to `https://<name>.duckdns.org` with their own account, and open **Live TV → 00s Xmas**. It works on Roku, Samsung, LG, Fire TV, Google/Android TV and Apple TV, and they get a proper channel guide.

How it fits together:

```
Friend's TV ──HTTPS 443──▶ Telus hub ──▶ Caddy (192.168.4.72:443) ──▶ Jellyfin :8096 ──▶ ErsatzTV :8409 (LAN only)
```

- **CPU:** ErsatzTV still does the single VAAPI encode for everyone. Its 1080p H.264/AAC output direct-plays on every TV app, so Jellyfin only *remuxes* it (repackages, no re-encode) for each viewer, which is cheap. Friend accounts are blocked from transcoding, so one odd client can't overload the i5.
- **Bandwidth:** ~7 Mbps per viewer against ~800 Mbps up. Not a concern.
- **Security:** Only Jellyfin is exposed, behind HTTPS, with one account per friend that can see Live TV and nothing else. ErsatzTV (no login), Radarr/Sonarr/Deluge etc. stay LAN-only. Your admin account is blocked from remote logins.
- **Public IP:** Telus residential IPs change; the DuckDNS container keeps the name pointed at the current one.

---

## 0. Fix Jellyfin Live TV after the IP change (do this first)

The server moved from 192.168.4.47 to **192.168.4.72**, so Jellyfin's Live TV source points at a dead address. In Jellyfin → **Dashboard → Live TV**, edit the M3U tuner and the XMLTV provider:

- M3U tuner: `http://192.168.4.72:8409/iptv/channels.m3u`. Also set **Simultaneous stream limit** to `0` (unlimited), and tick **Allow stream sharing** if your version has it.
- XMLTV: `http://192.168.4.72:8409/iptv/xmltv.xml?x=3`

Refresh guide data. Also re-point the living-room TV and phone apps to `http://192.168.4.72:8096`.

## 1. Check you have a real public IP

On the Telus hub (http://192.168.4.254), note the WAN/Internet IP on the Overview page. On the server, run:

```bash
curl -4 ifconfig.me
```

The two must match. If the hub shows `100.64.x.x`–`100.127.x.x` or another private address, Telus has you behind CGNAT and port forwarding can't work. Stop and tell Claude.

## 2. Get a free DuckDNS name

1. Go to https://www.duckdns.org and sign in (Google/GitHub/etc).
2. Add a subdomain, e.g. `chiefxmas` → `chiefxmas.duckdns.org`. It fills in your current IP.
3. Copy the **token** shown at the top of the page. Treat it like a password.

## 3. Add Caddy + DuckDNS to the server

Make sure nothing else is already using ports 80/443:

```bash
sudo ss -ltnp | grep -E ':(80|443)\b' || echo "80/443 free"
```

Create the Caddy config (replace the name):

```bash
cd /home/mjsbroadbent/media
mkdir -p caddy/data caddy/config
cat > caddy/Caddyfile <<'EOF'
chiefxmas.duckdns.org {
    reverse_proxy 127.0.0.1:8096
}
EOF
```

Add these two services under `services:` in `docker-compose.yml` (put your subdomain and token in):

```yaml
  caddy:
    image: caddy:2
    container_name: caddy
    network_mode: host
    restart: unless-stopped
    volumes:
      - ./caddy/Caddyfile:/etc/caddy/Caddyfile:ro
      - ./caddy/data:/data
      - ./caddy/config:/config

  duckdns:
    image: lscr.io/linuxserver/duckdns:latest
    container_name: duckdns
    network_mode: host
    restart: unless-stopped
    environment:
      - SUBDOMAINS=chiefxmas
      - TOKEN=paste-your-duckdns-token-here
      - TZ=Etc/GMT+7
```

Don't start them yet. Caddy needs the port forwards first so it can get its certificate.

## 4. Port forwards on the Telus hub

http://192.168.4.254 → **Firewall → Port Forwarding**, add two rules to **192.168.4.72**:

| Protocol | External port | Internal port | Why |
|---|---|---|---|
| TCP | 80 | 80 | Let's Encrypt certificate check (Caddy redirects everything else to HTTPS) |
| TCP | 443 | 443 | Jellyfin over HTTPS |

Don't forward 8096, 8409 or anything else.

Then start the new containers and watch Caddy get its certificate:

```bash
cd /home/mjsbroadbent/media
docker compose up -d caddy duckdns
docker logs -f caddy    # wait for "certificate obtained successfully", then Ctrl+C
```

## 5. Jellyfin settings

**Dashboard → Networking**
- **Allow remote connections to this server:** on.
- **Known proxies:** `127.0.0.1` (so Jellyfin sees friends' real IPs and its lockout works).
- Save, then `docker restart jellyfin`.

**Dashboard → Playback → Streaming**
- **Internet streaming bitrate limit:** leave it blank, or 20 Mbps or higher. A low limit here forces every remote viewer into a transcode.

**Your admin account** (Dashboard → Users → you)
- Use a long, unique password.
- Untick **Allow remote connections to this server**. You'll still manage Jellyfin from home; nobody can try your admin login from the internet.

**One account per friend** (Dashboard → Users → +)
- *Profile:* untick **Allow this user to manage the server**. Tick **Allow remote connections to this server**. Untick **Allow video playback that requires transcoding** and **Allow audio playback that requires transcoding**. Keep **Allow video playback that requires conversion without re-encoding** ticked (that's the cheap remux). Untick downloads and media deletion. Set **Maximum number of simultaneous user sessions** to `2`.
- *Access:* untick **Enable access to all libraries** and leave every library unticked. Tick **Allow Live TV access**. Untick **Allow Live TV recording management**.
- *Password:* give each a password and send it by Discord DM.

Friends will see only the 00s Xmas channel and its guide, not your movie and TV libraries.

## 6. What each friend does (paste this into Discord)

> **How to watch the 00s Xmas Marathon on your TV**
> 1. Install the **Jellyfin** app from your TV's app store:
>    - Roku, Samsung, LG, Fire TV, Google TV / Android TV / Shield: search "Jellyfin".
>    - Apple TV: install **Swiftfin**.
> 2. Server address: `https://chiefxmas.duckdns.org`
> 3. Sign in with the username and password I DM'd you.
> 4. Go to **Live TV** and pick **00s Xmas**. Phone/laptop also works: same address in a browser or the Jellyfin mobile app.
> If it freezes, back out and reopen the channel.

## 7. Test before Dec 18

- [ ] On a phone **with Wi-Fi off** (so it's on mobile data), open `https://chiefxmas.duckdns.org` and play Live TV for 10+ minutes.
- [ ] On the server, watch `top` while 2–3 devices play remotely. Expect a few small `ffmpeg` remux processes, not one per viewer pegging a core. In Jellyfin's Dashboard, active sessions should say **Direct Stream** or **Remux**, never **Transcode**.
- [ ] `curl -s localhost:8409/api/sessions` should still show a single session for channel 1.
- [ ] A remote friend on a Roku or Samsung/LG TV does a test watch (the real target devices).
- [ ] Confirm `http://<your public IP>:8409` and `:8096` do **not** load from mobile data.
- [ ] Day before: `docker compose pull jellyfin caddy && docker compose up -d` so Jellyfin is on the latest security fixes.

## Fallback: Discord Go Live

If a friend's TV app misbehaves on the night, someone in the voice channel can play the stream and screen-share it with Go Live. It's capped at 720p without Nitro and depends on that person's PC, so it's a backup only.
