from diagnose import classify

# 三组样本来自 2026-11-15 / 11-25 / 11-27 的真实排查（服务器侧均正常）
def test_peak_congestion():
    v, ev, _ = classify(100, 1000, server_ok=True, peak=True)
    assert v == "国际线路拥堵" and len(ev) == 3

def test_server_down():
    v, _, nxt = classify(100, 1000, server_ok=False)
    assert v == "服务器问题" and "不要先换线路" in nxt

def test_local_network():
    v, _, _ = classify(100, 800, server_ok=True, network_switch_helps=True)
    assert v == "本地网络问题"

def test_normal():
    v, _, _ = classify(100, 120, server_ok=True)
    assert v == "基本正常"

def test_insufficient_evidence():
    v, _, _ = classify(100, 250, server_ok=True)
    assert v == "证据不足"

if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn(); print("ok", name)
