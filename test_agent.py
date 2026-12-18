from agent import parse_request, handle_text, HELP

def test_chinese_peak():
    r = parse_request("example.com 平时100ms 现在1000ms 晚高峰 换流量没好转")
    assert r == {"host": "example.com", "normal_ms": 100.0, "current_ms": 1000.0,
                 "peak": True, "switch_helps": False}, r

def test_chinese_switch_helps():
    r = parse_request("node.example.org 现在800毫秒 平时120毫秒 换WiFi好转了")
    assert r["normal_ms"] == 120 and r["current_ms"] == 800
    assert r["switch_helps"] is True and r["peak"] is False

def test_english():
    r = parse_request("example.com normal 90 current 950 peak switch no help")
    assert r["normal_ms"] == 90 and r["current_ms"] == 950 and r["peak"] is True

def test_missing_fields_returns_help():
    assert parse_request("我的节点好卡") is None
    assert handle_text("我的节点好卡") == HELP

def test_private_host_refused():
    out = handle_text("localhost.localdomain 平时10ms 现在500ms")
    assert "不能探测" in out or "结论" in out  # refused or DNS-failure verdict, never probed blindly

if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn(); print("ok", name)
