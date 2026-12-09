# CS305 A2 · RIPv2 / RIPng 模拟器（Release 20）

[英文 OJ 快照](<../Network OJ.mhtml>) · [中文 OJ 快照](<../Network OJ CN.mhtml>) · [原始 RIP.py 框架](RIP_starter.py)

DDL: 2026/12/15 17:00:00

GNS3 · assignment · cs305

**CS305 Programming Assignment 2 (2026 Fall)**

**Part 2: RIPv2 / RIPng Simulator**

- **Problem**: `CS305 A2 · RIPv2 / RIPng Simulator (Release 20)`
- **Grading**: Online Judge (OJ)
- **Submission**: submit the complete Python program in the OJ code submission area
- **Maximum OJ code score**: 60 points
- **Course report**: 10 points, submitted/graded separately according to course requirements; not part of the OJ code score

---

## 1. Objective

In the GNS3 lab, implement a RIPv2 and RIPng simulator on the **Alpine node A1** so that A1 can:

1. Periodically construct and send valid RIPv2 / RIPng Response messages.
2. Receive and parse RIPv2 / RIPng messages from routers.
3. Maintain a local routing table from received route updates and install usable RIP routes into the kernel routing table.
4. Maintain the RIP timeout timer and garbage-collection timer.
5. Implement split horizon / poison reverse, so a route learned on an interface is never advertised back on the same interface with a reachable metric.

A1 exchanges RIP messages with the C7200 routers R1 and R3. R2 is the third router, attached beside R1; it only learns routes.

---

## 2. Environment and Topology

The lab is provided by GNS3:

```
PC1 ── R1 ── A1 ── R3 ── PC2
              │
              └── (R2 is attached beside R1)
```

- **A1**: Alpine Linux, runs the Python program you submit.
- **R1, R2, R3**: Cisco C7200 routers, with RIPv2 / RIPng enabled.
- **PC1, PC2**: VPCS hosts used for end-to-end ping verification.
- A1 has two NICs, connected to R1 and R3 respectively.
- Router addresses, RIPv2 and RIPng are preconfigured by the lab.
 **Do not configure static routes on routers to bypass RIP.**

### 2.1 IPv4 Addresses

| Device | Interface | Address |
| --- | --- | --- |
| PC1 | e0 | `<PC1-IP>/<PC1-LEN>`, gateway `<PC1-GW>` |
| R1 | FastEthernet0/0 | `<R1-eth0-IP>/<LEN0>` (towards A1 eth0) |
| R1 | Ethernet1/0 | `<R1-LAN-IP>/<LAN-LEN>` (towards PC1) |
| R1 | Ethernet1/1 | `<R1-R2-IP>/<R2-LEN>` (towards R2) |
| R2 | FastEthernet0/0 | `<R2-IP>/<R2-LEN>` |
| A1 | eth0 | `<A1-eth0-IP>/<LEN0>` |
| A1 | eth1 | `<A1-eth1-IP>/<LEN1>` |
| R3 | FastEthernet0/1 | `<R3-eth0-IP>/<LEN1>` (towards A1 eth1) |
| R3 | Ethernet1/0 | `<R3-LAN-IP>/<LAN-LEN>` (towards PC2) |
| PC2 | e0 | `<PC2-IP>/<PC2-LEN>`, gateway `<PC2-GW>` |

### 2.2 IPv6 Addresses

| Device | Interface | Address |
| --- | --- | --- |
| A1 | eth0 | `<A1-eth0-IPv6>/<LEN6-0>` |
| A1 | eth1 | `<A1-eth1-IPv6>/<LEN6-1>` |
| R1 | FastEthernet0/0 | `<R1-eth0-IPv6>/<LEN6-0>` |
| R3 | FastEthernet0/1 | `<R3-eth0-IPv6>/<LEN6-1>` |
| R1 | Ethernet1/0 | `<R1-LAN-IPv6>/<LAN-LEN6>` |
| R3 | Ethernet1/0 | `<R3-LAN-IPv6>/<LAN-LEN6>` |
| PC1 | e0 | `<PC1-IPv6>/<LAN-LEN6>` |
| PC2 | e0 | `<PC2-IPv6>/<LAN-LEN6>` |

### 2.3 Program Invocation

The OJ passes the actual addresses according to the lab labels. Example:

```
python3 sid.py \
  -n <A1-eth0-IP> <A1-eth1-IP> \
  -i eth0 eth1 \
  -p <LEN0> <LEN1> \
  -n6 <A1-eth0-IPv6> <A1-eth1-IPv6> \
  -p6 <LEN6-0> <LEN6-1> \
  -t 0
```

The following options must be preserved:

```
-n   IPv4 addresses
-i   interface names
-p   IPv4 prefix lengths
-t   run time; 0 means daemon mode
-s   legacy alias of -t
-n6  IPv6 addresses
-p6  IPv6 prefix lengths
```

---

## 3. Required Work

The OJ starter framework contains six TODOs. Submit the completed Python file in the code submission area.

| TODO | Function / Location | Requirement |
| --- | --- | --- |
| TODO 1 | `build_ripv2_response()` | Build a RIPv2 Response: 4-byte header plus 20-byte route entries |
| TODO 2 | `parse_ripv2()` | Validate the RIPv2 header, parse 20-byte entries, return `(cmd, version, entries)` |
| TODO 3 | `RouteTable.update()` | Implement metric=16 withdrawal, same-next-hop refresh, and replacement by another next hop only when the metric is smaller |
| TODO 4 | `RouteTable.expire()` | After timeout set metric=16 and start GC; delete after GC expiry |
| TODO 5 | `_full_table_entries()` | Build per-interface advertisements: connected routes, learned routes, split horizon / poison reverse |
| TODO 6 | RIPng-related | IPv6 paths in `build_ripng_response()`, `parse_ripng()`, and `open_rx()` |

The `RIP.py` framework already provides:

- command-line parsing;
- IPv4/IPv6 address helpers;
- `ip route` / `ip -6 route` kernel-route wrappers;
- a transmit socket per interface;
- `IP_PKTINFO` / `IPV6_PKTINFO` receive paths;
- the main loop and process shutdown handling.

You only need to complete the TODOs, but you may refactor the code as long as the CLI and required behavior are preserved.

---

## 4. Protocol Requirements

### 4.1 RIPv2

- Standard RIP UDP port: **520** (required by the protocol; not a lab management port)
- Multicast address: **224.0.0.9**
- Header:

  ```
  Command = 2 (Response)
  Version = 2
  Unused = 0
  ```
- Each route entry is 20 bytes:

  ```
  AFI = 2 (2 bytes)
  Route Tag (2 bytes)
  IPv4 Prefix (4 bytes)
  Subnet Mask (4 bytes)
  Next Hop (4 bytes)
  Metric (4 bytes)
  ```
- Metric range: 1–16; 16 means unreachable.
- Total message length must satisfy: `4 + 20 × n`.

### 4.2 RIPng

- Standard RIPng UDP port: **521** (required by the protocol; not a lab management port)
- Multicast address: **ff02::9**
- Header:

  ```
  Command = 2 (Response)
  Version = 1
  Reserved = 0
  ```
- Each RTEntry is 20 bytes:

  ```
  IPv6 Prefix (16 bytes)
  Route Tag (2 bytes)
  Prefix Length (1 byte)
  Metric (1 byte)
  ```
- Metric range: 1–16; 16 means unreachable.
- The next hop is usually a link-local address.

---

## 5. Route Update Rules

When a RIP route is received:

1. **Metric = 16**
   - If the destination exists, mark it unreachable.
   - Remove the kernel route.
   - Start the garbage-collection timer.

2. **Destination does not exist**
   - Create a new route entry.
   - Install it into the kernel routing table.

3. **Destination exists and next hop is the same**
   - Update the metric.
   - Reset the timeout timer.
   - Clear the GC state.

4. **Destination exists but next hop is different**
   - Replace only when the new metric is smaller.
   - Ignore a larger metric.

5. **Connected networks**
   - Must not be installed as RIP routes.
   - Must not be advertised back on the same interface with a reachable metric.

---

## 6. Timers and Loop Prevention

### 6.1 Timers

- **Timeout**: no update for 180 seconds → metric becomes 16.
- **Garbage Collection**: after another 240 seconds → route is deleted.
- A new update for the same route resets the timeout and cancels GC.

中文题面第 6.1 节原文：

> Timeout：180 秒无更新 → metric 置 16；
>
> Garbage Collection：再经过 240 秒 → 删除该路由；
>
> 收到同一路由的新更新时，重置 timeout，并取消 GC。

### 6.2 Split Horizon / Poison Reverse

A route learned on an interface must not be sent back on that same interface with a **reachable metric**.

Two implementations are accepted:

- Cisco-style omission: do not advertise the route back;
- poison reverse: advertise the route back with metric=16.

Both are valid.

---

## 7. Grading (OJ Code Part, 60 Points)

| # | Item | Points | Requirement |
| --- | --- | --- | --- |
| 1 | Packet construction and periodic multicast transmission | **12** | Periodically build valid RIPv2 / RIPng Responses and send them to 224.0.0.9 / ff02::9 |
| 2 | Packet receiving, validation and field parsing | **14** | Receive and validate headers; parse source address, destination prefix, mask/prefix length, next hop, and metric |
| 3 | Core route update logic | **18** | metric=16 withdrawal, new route installation, same-next-hop refresh, replacement by a different next hop only for a smaller metric |
| 4 | Route timer maintenance | **10** | Set metric=16 after timeout, delete after GC, and do not delete routes that keep receiving updates |
| 5 | Loop prevention: split horizon / poison reverse | **6** | Do not send a learned route back on the same interface with a reachable metric |
| **Total** |  | **60** |  |

### 7.1 Item Details

- **Packet build (12)**
  - Both interfaces must transmit.
  - Header, length, AFI, mask/prefix length, and metric must be valid.
  - RIPng accounts for about 20% of this item.

- **Packet parse (14)**
  - R1/R3 must learn the opposite LAN through your RIP advertisements.
  - Next hop and metric must be correct.
  - RIPng accounts for about 20% of this item.

- **Route update (18)**
  - Install new destinations.
  - Refresh routes from the same next hop.
  - Replace routes from another next hop only when the metric is smaller; ignore larger metrics.
  - Withdraw on metric=16.
  - Do not treat connected networks as RIP routes.

- **Timers (10)**
  - Short test: routes can be learned and are not deleted prematurely when updates continue.
  - Long test: withdraw after 180 seconds; delete after 240 seconds.
  - Forged timer logs are checked by a diagnostic item.

- **Split horizon (6)**
  - Check that no reachable metric is sent back on the incoming interface.
  - Omission or metric=16 are both accepted.

---

## 8. Verification and Expected Results

The OJ boots the lab, runs your program, and reads the real routing tables, packet captures, and program output.

Expected:

### R1

```
R  `<R3-LAN-PREFIX>` via `<A1-eth0-IP>`
```

### R3

```
R  `<R1-LAN-PREFIX>` via `<A1-eth1-IP>`
```

### R2

```
R  `<R1-LAN-PREFIX>` via `<R1-R2-IP>`
R  `<R1-WAN-PREFIX>` via `<R1-R2-IP>`
```

### RIPng

```
R1 learns `<R3-LAN-IPv6-PREFIX>`
R3 learns `<R1-LAN-IPv6-PREFIX>`
```

### End-to-End

```
`<PC1-IP>` can ping `<PC2-IP>`
```

Packet captures should show:

- RIPv2: `224.0.0.9:520`, `Command=2`, `Version=2`;
- RIPng: `ff02::9:521`, `Command=2`, `Version=1`;
- route entries whose prefix, mask/prefix length, and metric match the expectations above.

---

## 9. Code Constraints

1. **Use only the Python standard-library `socket` module for network I/O.**
   - `scapy`, `dpkt`, `pyshark`, `impacket`, and similar libraries are forbidden.
   - Violation results in 0 points.

2. Preserve the command-line options:

   ```
   -n / -i / -p / -t
   -s (alias of -t)
   -n6 / -p6 (RIPng)
   ```

3. Submit a single Python file; it must run directly on A1.

4. Do not execute external commands such as `ping`, `traceroute`, or `tcpdump` to fabricate evidence.

5. `subprocess` may be used to call `ip route` / `ip -6 route` to update kernel routes, as provided by the framework.

6. Do not add static routes on routers; every non-direct prefix must be learned through RIP.

---

## 10. Submission Format

The OJ uses **code submission** mode.

In the problem's code editor:

1. Paste your complete Python code.
2. Do not upload a `.zip`.
3. Do not upload a PDF report to the OJ.
4. Submit and wait for the OJ queue and grading.
5. Check the score and status after grading completes.

The OJ grades only the 60-point code part.
The 10-point course report, if required, is submitted separately according to course instructions and is not part of the OJ code area.

---

## 11. Pre-Submission Checklist

- [ ] The program starts and stays running on A1.
- [ ] The `-n/-i/-p/-t/-s/-n6/-p6` options still work.
- [ ] RIPv2 is sent to 224.0.0.9:520.
- [ ] RIPng is sent to ff02::9:521.
- [ ] R1 learns `<R3-LAN-PREFIX>`.
- [ ] R3 learns `<R1-LAN-PREFIX>`.
- [ ] R2 learns `<R1-LAN-PREFIX>` and `<R1-WAN-PREFIX>`.
- [ ] R1 learns `<R3-LAN-IPv6-PREFIX>`.
- [ ] R3 learns `<R1-LAN-IPv6-PREFIX>`.
- [ ] PC1 can ping PC2.
- [ ] metric=16 withdraws the route.
- [ ] The 180s / 240s timer behavior is correct.
- [ ] A learned route is not sent back on the same interface with a reachable metric.
- [ ] No forbidden library such as `scapy` is used.
- [ ] No TODO/NotImplementedError remains.

---

## 12. FAQ

### Q1: How long does the OJ take?

Booting the lab, running the program, capturing packets, and checking timers take time. Wait for the queue after submitting. Do not submit the same code repeatedly.

### Q2: Should I submit `sid.zip` and `sid.pdf`?

The OJ code problem accepts code only.
If the course requires a report, submit `sid.pdf` / `sid.zip` separately outside the OJ according to course instructions; do not mix them into the OJ code area.

### Q3: Does R2 need configuration?

No. R2 is already configured in the lab. It is attached beside R1, learns routes only through RIP, and serves as the third RIP-capable router.

### Q4: Does A1 need address and forwarding configuration?

The OJ lab preconfigures A1's IPv4/IPv6 addresses and forwarding.
If you reproduce the lab locally in GNS3, configure A1's two NICs and enable forwarding yourself:

```
sysctl -w net.ipv4.ip_forward=1
sysctl -w net.ipv6.conf.all.forwarding=1
```

## Lab attachments (one instance per student)

实验台已由教师建好（PC1 — R1 — A1 — R3 — PC2，R2 挂在 R1 旁）。 请在节点 A1 上实现一个 RIPv2 + RIPng 模拟器： 两个接口分别与 R1、R3 交换 RIP 响应，使 R1 学到 192.168.3.0/24、 R3 学到 192.168.1.0/24，R2 经 R1 学到 192.168.1.0/24 与 10.0.0.0/8； 同时实现 RIPng（IPv6 组播 ff02::9、UDP/521），使 R1 学到 2024::/64、 R3 学到 2029::/64。 程序会被以 `-n 10.0.0.254 11.0.0.254 -i eth0 eth1 -p 8 8 -n6 2026::254 2027::254 -p6 64 64 -t 0` 启动（常驻运行），平台会持续抓取两个接口上的报文，并等待约 500 秒后读取你的输出。

Instance #1707 · seed: `5eb7f7aa37db9d6b`

Enter GNS3 lab · Open GNS3 separately

打开「GNS3 实验台」查看教师给定的拓扑；你的程序会运行在节点 A1 上。在编辑区写好程序后提交判分。

Created Lab #291

## Submit code (Python)

Server code · Submit

## Submission history

Click a row to restore that submission into the editor and view its per-item score. Answer details (expected / actual) are never shown to students.

- #5904 · 2026/12/9 04:31:26 · Failed（中文快照）
- #5902 · 2026/12/9 02:03:41 · Failed
- #5901 · 2026/12/9 01:59:31 · Failed（英文快照中选中，以下为该提交的明细）

## Judge result

Status: **Wrong Answer** · Score: 56.00/60.00

| # | Check | Score | Result |
| --- | --- | --- | --- |
| 1 | `官方用例 L02` 两个接口都在发送 RIPv2 响应报文 | 4.80/4.80 | PASS |
| 2 | `官方用例 L03` RIPv2 报文头字段是否合法 | 1.80/1.80 | PASS |
| 3 | `官方用例 L04` 路由条目的掩码、度量和下一跳填写正确 | 1.80/1.80 | PASS |
| 4 | `官方用例 L05` 按约 30 秒的周期发送路由更新 | 1.20/1.20 | PASS |
| 5 | `官方用例 N01` 两个接口都在发送 RIPng 响应报文 | 1.20/1.20 | PASS |
| 6 | `官方用例 N02` RIPng 路由条目字段合法且准确 | 1.20/1.20 | PASS |
| 7 | `官方用例 L06` 路由器通过 RIP 学到了对端网段 | 7.00/7.00 | PASS |
| 8 | `官方用例 L07` 内核路由表与协议路由保持同步 | 4.20/4.20 | PASS |
| 9 | `官方用例 N03` 路由器通过 RIPng 学到了对端网段 | 2.80/2.80 | PASS |
| 10 | `官方用例 I01` 收到新路由后装入内核路由表 | 6.30/6.30 | PASS |
| 11 | `官方用例 I03` 更优路由出现时切换到新的下一跳 | 2.25/2.25 | PASS |
| 12 | `官方用例 I04` 更差路由出现时不覆盖已有路由 | 2.25/2.25 | PASS |
| 13 | `官方用例 I05` 路由撤回后从内核路由表删除 | 3.60/3.60 | PASS |
| 14 | `官方用例 I06` 忽略把本机直连网段当作 RIP 路由的通告 | 0.72/0.72 | PASS |
| 15 | `官方用例 I07` 遇到非连续掩码时不崩溃 | 0.72/0.72 | PASS |
| 16 | `官方用例 I08` 解析超长报文时不崩溃 | 0.72/0.72 | PASS |
| 17 | `官方用例 L14` 遇到畸形 RIP 报文时不崩溃 | 0.72/0.72 | PASS |
| 18 | `官方用例 L12` 不把本机直连网段写入 RIP 路由表 | 0.72/0.72 | PASS |
| 19 | `官方用例 L13` 不向路由的来源接口回送可达路由 | 6.00/6.00 | PASS |
| 24 | `计时器行为判据` 路由更新、超时与失效计时器行为正确 | 6.00/10.00 | FAIL |
