# Route Doctor — Chinese VPS node route diagnostics

An ASI:One agent for Chinese-speaking users who self-host proxy/VPN
nodes and cannot tell why their connection suddenly lags.

Send it one line, in Chinese or English:

```
example.com 平时100ms 现在1000ms 晚高峰 换流量没好转
```

It probes the host live (DNS + HTTPS timing from outside your
network), combines that with your reported latency, time of day and
network-switch result, and replies with a three-way verdict —
server problem, international route congestion, or local network —
plus the evidence and the next step. No more rebooting a healthy
server at peak hour.

## How it works

- `diagnose.py` — deterministic core: live DNS/HTTPS probe +
  rule-based classification. This is the source of truth.
- `agent.py` — Fetch.ai uAgents wrapper speaking Agent Chat
  Protocol 0.3.0, so the main flow runs inside ASI:One.
  `hosted_agent.py` is the single-file version running on
  Agentverse hosted agents.
- `nebius_polish.py` — optional Nebius Token Factory layer: when
  `NEBIUS_API_KEY` is set, a model served through Token Factory's
  OpenAI-compatible API (`https://api.tokenfactory.nebius.com/v1`)
  rewrites the verdict in natural Chinese. Facts and numbers are
  never changed, and any API failure falls back to the raw verdict.

Safety: only public hostnames are accepted. Private/reserved
addresses are rejected (SSRF guard), and node links, UUIDs or keys
are never requested or stored.

## Run it

```bash
pip install "uagents==0.25.5"
AGENT_SEED_PHRASE='<your own long random phrase>' python agent.py
# optional polish layer:
NEBIUS_API_KEY='<your Token Factory key>' python agent.py
python test_diagnose.py && python test_agent.py
```

Live agent: https://agentverse.ai/agents/details/agent1qtu52ry5qr86upug7maueerscsu8q4qtqwjth5nh4x7n63ljczttvxm67wq/profile

Built solo for Merry Shipmas 2026 (Fetch.ai challenge, Nebius +
Luxor power-ups).
