#!/usr/bin/env python3
"""VPS route diagnostic core: live probes + evidence-based classification.

No accounts, no node links, no keys are accepted or stored. The user supplies
only a hostname and the latency they observe locally; the tool checks the
server side from the outside (DNS + HTTPS) and classifies the problem as
server / international-transit congestion / local network, with evidence.
Stdlib only, so it can run inside an ASI:One agent, a web page backend,
or a plain CLI without extra dependencies.
"""
import argparse, json, socket, ssl, time, urllib.request, urllib.error
from dataclasses import dataclass, field, asdict

@dataclass
class Probe:
    host: str
    dns_ok: bool = False
    addresses: list = field(default_factory=list)
    https_status: int | None = None
    https_ms: float | None = None
    error: str | None = None

def probe(host: str, timeout: float = 6.0) -> Probe:
    p = Probe(host=host)
    try:
        infos = socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)
        p.addresses = sorted({i[4][0] for i in infos})
        p.dns_ok = bool(p.addresses)
    except Exception as e:
        p.error = f"DNS: {e}"
        return p
    req = urllib.request.Request(f"https://{host}/", method="HEAD",
                                 headers={"User-Agent": "route-diagnostic/0.1"})
    t0 = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=timeout,
                                    context=ssl.create_default_context()) as r:
            p.https_status = r.status
    except urllib.error.HTTPError as e:      # any HTTP reply = server is up
        p.https_status = e.code
    except Exception as e:
        p.error = f"HTTPS: {e}"
    p.https_ms = round((time.monotonic() - t0) * 1000, 1)
    return p

def classify(normal_ms, current_ms, server_ok, peak=False, network_switch_helps=None):
    """Return (verdict, evidence[], next_step) in Chinese, conclusion first."""
    ev, ratio = [], (current_ms / normal_ms if normal_ms else 0)
    ev.append(f"当前延迟 {current_ms:g}ms，平时约 {normal_ms:g}ms（{ratio:.1f} 倍）")
    ev.append("服务器侧外部检查正常（DNS 解析、HTTPS 有响应）" if server_ok
              else "服务器侧外部检查异常（DNS 或 HTTPS 无响应）")
    if peak: ev.append("正值晚高峰，普通国际线路最堵的时段")
    if network_switch_helps is True: ev.append("换网络（WiFi/流量互换）后明显好转")
    if network_switch_helps is False: ev.append("换网络后没有好转")
    if not server_ok:
        return "服务器问题", ev, "先查实例是否运行、服务进程与日志、证书是否过期，不要先换线路。"
    if network_switch_helps is True:
        return "本地网络问题", ev, "问题在当前 WiFi/运营商这一段；换网络使用，或重启路由器后再测。"
    if ratio >= 3 and (peak or network_switch_helps is False):
        return "国际线路拥堵", ev, "服务器没坏，别重启。非高峰时段再测一次对照；长期如此再考虑换区域/商家，先建先测再删旧的。"
    if ratio < 1.5:
        return "基本正常", ev, "延迟在平时范围内；若仍卡，查客户端配置与本地网络。"
    return "证据不足", ev, "补三样再判断：是否晚高峰、换网络是否好转、服务器侧检查结果。"

def diagnose(host, normal_ms, current_ms, peak=False, network_switch_helps=None):
    p = probe(host)
    server_ok = p.dns_ok and p.https_status is not None
    verdict, evidence, nxt = classify(normal_ms, current_ms, server_ok, peak, network_switch_helps)
    return {"host": host, "probe": asdict(p), "verdict": verdict,
            "evidence": evidence, "next_step": nxt}

if __name__ == "__main__":
    a = argparse.ArgumentParser(description="VPS 节点线路诊断（不存节点链接/密钥）")
    a.add_argument("host"); a.add_argument("--normal", type=float, required=True)
    a.add_argument("--current", type=float, required=True)
    a.add_argument("--peak", action="store_true")
    a.add_argument("--switch-helps", choices=["yes", "no"])
    x = a.parse_args()
    r = diagnose(x.host, x.normal, x.current, x.peak,
                 {"yes": True, "no": False}.get(x.switch_helps))
    print(json.dumps(r, ensure_ascii=False, indent=2))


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


agent = Agent(name="route-doctor")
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

