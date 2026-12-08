# Remote viewing for friends (Tailscale)

Friends watch the ErsatzTV channel directly in VLC over Tailscale. Nothing needs a port forward on the Telus hub, there is no domain or dynamic DNS to buy, and only the stream path (`/iptv/...`) is visible to them. The ErsatzTV web UI and API (which have no login) stay private.

Why this setup:

- **One transcode for everyone.** ErsatzTV runs one FFmpeg session per channel and every viewer (the living-room TV included) reads the same output. Going through Jellyfin instead could start a separate remux or transcode per remote viewer, which the i5-4570 can't afford.
- **Upload is the only thing that scales with viewers.** Each remote viewer pulls the full ~6.2 Mbps feed (6000 kbps video + audio). Budget about **7 Mbps per remote viewer**:

  | Remote viewers | Upload needed |
  |---|---|
  | 5 | ~35 Mbps |
  | 10 | ~70 Mbps |
  | 15 | ~105 Mbps |

  Run a speed test on the fiber and keep at least 30% headroom. If it's tight, lower the ErsatzTV FFmpeg profile bitrate (e.g. 4500 kbps).
- **Security.** Friends only get port 443 on the server, and Tailscale Serve only exposes `/iptv`. They can't reach the ErsatzTV admin UI, Jellyfin, SSH or anything else on the LAN.

---

## 0. Fix Jellyfin Live TV after the IP change (do this first)

The server moved from 192.168.4.47 to 192.168.4.72, so the living-room TV's Live TV source is pointing at a dead address. In Jellyfin → Dashboard → Live TV, edit the M3U tuner and the XMLTV provider:

- M3U tuner: `http://192.168.4.72:8409/iptv/channels.m3u`
- XMLTV: `http://192.168.4.72:8409/iptv/xmltv.xml?x=3`

Then refresh the guide data. Also re-point the Jellyfin app on the TV and phone to `http://192.168.4.72:8096`.

## 1. Install Tailscale on the server (once)

SSH in (`ssh mjsbroadbent@192.168.4.72`, the server's DHCP reservation on the Telus Wi-Fi hub since the Dec 8 switch to fiber), then:

```bash
curl -fsSL https://tailscale.com/install.sh | sh
sudo tailscale up
```

Open the login link it prints and sign in. In the [admin console](https://login.tailscale.com/admin/machines):

- Name the machine `homeserver` if it isn't already.
- `...` menu → **Disable key expiry** (so it doesn't drop off mid-marathon).
- **DNS** page → make sure **MagicDNS** and **HTTPS Certificates** are both enabled.

Note your tailnet name from the DNS page (something like `tail1234.ts.net`). The server's address is then `homeserver.tail1234.ts.net`.

## 2. Expose only the stream path

```bash
sudo tailscale serve --bg --set-path=/iptv http://127.0.0.1:8409/iptv
tailscale serve status
```

`--bg` keeps it running across reboots.

Test from the laptop (install Tailscale on it and sign in with the same account). Open this URL in VLC (**Media → Open Network Stream**):

```
https://homeserver.tail1234.ts.net/iptv/channel/1.ts
```

If you get a 404, Serve didn't strip the `/iptv` prefix. Run `sudo tailscale serve reset`, then rerun step 2 with the target `http://127.0.0.1:8409` (no `/iptv` on the end).

## 3. Lock down what friends can reach

Admin console → **Access controls** → replace the `grants` section (keep the existing `ssh` section) with:

```json
"grants": [
  { "src": ["autogroup:member"], "dst": ["*"],  "ip": ["*"] },
  { "src": ["autogroup:shared"], "dst": ["*"],  "ip": ["443"] }
],
```

The default policy (`"src": ["*"]`) also covers invited users and would give them every port. `autogroup:shared` means "anyone I shared a machine with", and the rule only narrows access to the machines you actually shared.

## 4. Invite each friend

Admin console → Machines → `homeserver` → `...` → **Share** → copy the invite link (or enter their email). Send one link per friend in Discord DMs. Unused links expire after 30 days, so send them now.

## 5. What each friend does (paste this into Discord)

> 1. Install **Tailscale** (tailscale.com/download, free) and **VLC** on whatever you'll watch on (PC, Mac, phone, Apple TV, Android TV / Fire TV / Shield all work).
> 2. Sign in to Tailscale with any Google/Microsoft/Apple account, then open the invite link I sent you and accept it.
> 3. With Tailscale switched on, open VLC → Open Network Stream →
>    `https://homeserver.tail1234.ts.net/iptv/channel/1.ts`
> 4. That's live. If it ever freezes, stop and reopen the stream.

## 6. Test before Dec 18

- [ ] Speed test on the fiber; note the upload.
- [ ] One remote friend watches for 15+ minutes. On the server, run `tailscale status`: their line should say `direct`. If it says `relay "sea"` (or similar), throughput is capped. Fix it on the Telus Wi-Fi hub (http://192.168.4.254): **Firewall → Port Forwarding**, add UDP 41641 → 192.168.4.72:41641. This is the only forward this setup ever needs; don't forward 8096 or 8409.
- [ ] `curl -s localhost:8409/api/sessions` while two people watch: there should still be a single session for channel 1.
- [ ] Have someone confirm `http://homeserver.tail1234.ts.net:8409` does **not** load for them (proves the ACL works).

## Fallback: Discord Go Live

If a friend can't get Tailscale working, someone in the voice channel plays the stream in VLC and screen-shares it with Go Live. It works with zero setup, but it's capped at 720p/30 without Nitro, the quality is worse, and it depends on that person's PC and upload for 47 hours. Use it as the emergency backup, not the plan.
