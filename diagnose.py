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
