#!/usr/bin/env python3
"""Route Doctor — ASI:One / Agentverse chat agent (Agent Chat Protocol).

Wraps diagnose.py: live outside-in DNS + HTTPS probe of a public hostname,
combined with the latency / time-of-day / network-switch result the user
reports, returning a conclusion-first Chinese verdict
(server / transit congestion / local network).

No LLM API key is needed: the tool execution *is* the product.
Never accepts node links, UUIDs, passwords or keys — hostname only.

Run locally (mailbox agent):
    pip install "uagents==0.25.5"
    AGENT_SEED_PHRASE='<your own long random phrase>' python agent.py
Then open the Agent inspector URL from the log, Connect -> Mailbox,
and Chat with Agent from the Agentverse profile.

Agentverse-hosted variant: paste this file + diagnose.py into the hosted
editor and delete the `if __name__ == "__main__": agent.run()` block
(the platform runs the agent for you).
"""
import asyncio
import ipaddress
import os
import re
import socket

from uagents import Agent, Context, Protocol
from uagents_core.contrib.protocols.chat import (
    ChatAcknowledgement,
    ChatMessage,
    EndSessionContent,
    TextContent,
    chat_protocol_spec,
)

from diagnose import diagnose

HOST_RE = re.compile(r"\b((?:[a-zA-Z0-9-]+\.)+[a-zA-Z]{2,})\b")
NUM = r"(\d+(?:\.\d+)?)\s*(?:ms|毫秒)?"

HELP = (
    "我是 Route Doctor，帮你判断节点卡顿是服务器、国际线路还是本地网络的问题。\n"
    "这样发我就行（只发域名，不要发节点链接/UUID/密钥）：\n"
    "example.com 平时100ms 现在1000ms 晚高峰 换流量没好转\n"
    "我会现场从外部探测该域名的 DNS 和 HTTPS，再结合你报的延迟给结论、依据和下一步。"
)


def parse_request(text: str) -> dict | None:
    """Extract {host, normal_ms, current_ms, peak, switch_helps} or None."""
    host_m = HOST_RE.search(text)
    if not host_m:
        return None
    host = host_m.group(1).lower()

    def labelled(*labels):
        for label in labels:
            m = re.search(label + r"\s*[:：]?\s*" + NUM, text, re.I)
            if m:
                return float(m.group(1))
        return None

    normal = labelled("平时", "正常", "normal", "baseline", "usual")
    current = labelled("现在", "当前", "卡的时候", "current", "now")
    if normal is None or current is None:
        nums = [float(n) for n in re.findall(r"(\d+(?:\.\d+)?)\s*(?:ms|毫秒)", text, re.I)]
        if normal is None and current is None and len(nums) >= 2:
            normal, current = nums[0], nums[1]
        elif normal is None and nums:
            normal = nums[0]
        elif current is None and nums:
            current = nums[-1]
    if not normal or not current:
        return None

    peak = bool(re.search(r"晚高峰|高峰|peak|晚上|夜里|evening", text, re.I))
    switch_helps = None
    if re.search(r"换.{0,6}(没|没有|无).{0,4}(好转|改善|用)|switch.{0,10}(no|didn|doesn)", text, re.I):
        switch_helps = False
    elif re.search(r"换.{0,6}(好转|改善|正常|快了)|switch.{0,10}(help|better|fixed)", text, re.I):
        switch_helps = True
    return {"host": host, "normal_ms": normal, "current_ms": current,
            "peak": peak, "switch_helps": switch_helps}


def is_public_host(host: str) -> bool:
    """Refuse to probe private/reserved addresses (anti-SSRF for a public agent)."""
    try:
        infos = socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)
    except Exception:
        return True  # let diagnose() report the DNS failure as evidence
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_reserved or ip.is_link_local:
            return False
    return True


def handle_text(text: str) -> str:
    req = parse_request(text)
    if req is None:
        return HELP
    if not is_public_host(req["host"]):
        return "结论：这个域名解析到内网/保留地址，我不能探测。请换成你的公网域名再试。"
    r = diagnose(req["host"], req["normal_ms"], req["current_ms"],
                 peak=req["peak"], switch_helps=req["switch_helps"])
    p = r["probe"]
    probe_line = (
        f"外部探测：DNS {'正常' if p['dns_ok'] else '失败'}，"
        f"HTTPS {'状态 ' + str(p['https_status']) if p['https_status'] else '无响应'}"
        + (f"，耗时 {p['https_ms']}ms" if p["https_ms"] else "")
        + (f"（{p['error']}）" if p["error"] else "")
    )
    lines = [f"结论：{r['verdict']}（{req['host']}）", "", "依据："]
    lines += [f"- {e}" for e in r["evidence"]]
    lines += [f"- {probe_line}", "", f"下一步：{r['next_step']}"]
    return "\n".join(lines)


agent = Agent(
    name="route-doctor",
    seed=os.environ.get("AGENT_SEED_PHRASE", "route-doctor-change-me-before-registering"),
    port=8001,
    mailbox=True,
    publish_agent_details=True,
)
protocol = Protocol(spec=chat_protocol_spec)


@protocol.on_message(ChatMessage)
async def handle_message(ctx: Context, sender: str, msg: ChatMessage):
    await ctx.send(sender, ChatAcknowledgement(acknowledged_msg_id=msg.msg_id))
    text = "".join(item.text for item in msg.content if isinstance(item, TextContent))
    try:
        # diagnose() does blocking socket/HTTPS work; keep the event loop free.
        reply = await asyncio.to_thread(handle_text, text)
    except Exception as err:  # never leave the user without an answer
        ctx.logger.exception("diagnosis failed: %s", err)
        reply = "结论：这次探测没跑完（内部错误）。稍后再发一次同样的信息试试。"
    await ctx.send(sender, ChatMessage(content=[
        TextContent(type="text", text=reply),
        EndSessionContent(type="end-session"),
    ]))


@protocol.on_message(ChatAcknowledgement)
async def handle_ack(ctx: Context, sender: str, msg: ChatAcknowledgement):
    pass


agent.include(protocol, publish_manifest=True)

if __name__ == "__main__":
    agent.run()
