# Computer Networking Homework 3

## Q1

> Consider a router that interconnects three subnets: Subnet 1, Subnet 2, and Subnet 3. Suppose all of the interfaces in each of these three subnets are required to have the prefix 223.1.17/24. Also suppose that Subnet 1 is required to support at least 60 interfaces, Subnet 2 is to support at least 90 interfaces, and Subnet 3 is to support at least 12 interfaces. Provide three network addresses (of the form a.b.c.d/x) that satisfy these constraints.

With $h$ host bits, $2^h-2$ addresses are usable after reserving the network and broadcast addresses.

| Subnet | Network address | Last-octet range | Usable interfaces |
|---|---|---|---|
| 1 | `223.1.17.128/26` | 128–191 | $2^6-2=62 \ge 60$ |
| 2 | `223.1.17.0/25` | 0–127 | $2^7-2=126 \ge 90$ |
| 3 | `223.1.17.192/28` | 192–207 | $2^4-2=14 \ge 12$ |

> **Review — CIDR and subnet sizes.** A prefix of length $p$ leaves $32-p$ host bits. Pick the smallest block with enough usable addresses, then place each block on its own boundary. The three-subnet example on pp. 47–48 follows the same steps. [Week 10, p. 44](../lecture/Week10-Network.pdf#page=44) · [pp. 47–48](../lecture/Week10-Network.pdf#page=47)

## Q2

> An undirected network consists of four routers x, y, z, and w. Its only links and their costs are c(x, y) = 4, c(x, z) = 12, c(y, w) = 1, c(z, w) = 1, and c(y, z) = 3. Each link has the same cost in both directions; there are no other links. The routers use distance-vector routing with poisoned reverse. Track only distances to destination x. All answers may be given using text, lists, or tables; no topology drawing is required.
>
> (a) After routing has stabilized, what distance to x does each of w, y, and z advertise to each of its neighbors among the other two routers?
>
> (b) Now the cost of link (x, y) increases from 4 to 16, while all other costs remain unchanged. Can a count-to-infinity problem occur despite poisoned reverse? Explain. If it occurs, state your message-update schedule and iteration-counting convention, show the updates until convergence, and give the final distances and next hops.
>
> (c) Choose a new value for c(y, z) to be installed before the cost of (x, y) changes from 4 to 16. Justify why your choice prevents count-to-infinity during this change.

### (a)

With **poisoned reverse**, if a router reaches $x$ through a neighbor, it tells that neighbor its distance to $x$ is $\infty$. It tells its other neighbors its current distance to $x$.

**Shortest distances after routing has stabilized**

| From / To | $x$ | $y$ | $z$ | $w$ |
|---|---:|---:|---:|---:|
| $x$ | 0 | 4 | 6 | 5 |
| $y$ | 4 | 0 | 2 | 1 |
| $z$ | 6 | 2 | 0 | 1 |
| $w$ | 5 | 1 | 1 | 0 |

**Advertised distances to $x$**

| Router | Distance to $x$ | Next hop | To $w$ | To $y$ | To $z$ |
|---|---:|---|---:|---:|---:|
| $w$ | 5 | $y$ | — | $\infty$ | 5 |
| $y$ | 4 | $x$ | 4 | — | 4 |
| $z$ | 6 | $w$ | $\infty$ | 6 | — |

### (b)

**Yes.** Round 0 is the old stable state. The cost changes just before round 1. In each round, all routers update together using the previous round’s advertisements.

In round 1, $w$ has advertised $\infty$ to $y$, but $z$ has advertised 6. So $y$ chooses $z$ and creates the loop $y\to z\to w\to y$.

$$
D_y(x)=\min\{16,\;1+\infty,\;3+6\}=9.
$$

Each entry gives the distance to $x$ and the next hop. Router $x$ always has distance 0 to itself.

| Round | $y$ | $w$ | $z$ |
|---:|---|---|---|
| 0 | 4 via $x$ | 5 via $y$ | 6 via $w$ |
| 1 | 9 via $z$ | 5 via $y$ | 6 via $w$ |
| 2 | 9 via $z$ | 10 via $y$ | 6 via $w$ |
| 3 | 9 via $z$ | 10 via $y$ | 11 via $w$ |
| 4 | 14 via $z$ | 10 via $y$ | 11 via $w$ |
| 5 | 14 via $z$ | 15 via $y$ | 11 via $w$ |
| 6 | 14 via $z$ | 15 via $y$ | 12 via $x$ |
| 7 | 15 via $z$ | 13 via $z$ | 12 via $x$ |
| **8** | **14 via $w$** | **13 via $z$** | **12 via $x$** |

Poisoned reverse blocks a two-router loop. Here the bad estimate goes around three routers, gaining $3+1+1=5$ per lap. In round 6, $z$ takes its direct link to $x$ and breaks the loop. Round 8 gives the final routes. Round 9 makes no changes.

### (c)

**$c(y,z)=99$.** Round 0 is stable with this new cost. As in (b), $c(x,y)$ rises to 16 just before round 1. Router $y$ keeps its direct route to $x$ because

$$
D_y(x)=\min\{16,\;1+\infty,\;99+6\}=16.
$$

| Round | $y$ | $w$ | $z$ |
|---:|---|---|---|
| 0 | 4 via $x$ | 5 via $y$ | 6 via $w$ |
| 1 | 16 via $x$ | 5 via $y$ | 6 via $w$ |
| 2 | 16 via $x$ | 17 via $y$ | 6 via $w$ |
| 3 | 16 via $x$ | 17 via $y$ | 12 via $x$ |
| 4 | 16 via $x$ | 13 via $z$ | 12 via $x$ |
| **5** | **14 via $w$** | **13 via $z$** | **12 via $x$** |

The $y$–$z$ link alone costs more than either direct route to $x$, so the three-router loop cannot form. Round 5 gives the final path $y\to w\to z\to x$. Round 6 makes no changes.

> **Review — Distance vectors and poisoned reverse.** For each neighbor, add the link cost to the distance it advertised. The smallest sum gives the new distance and next hop. Use the previous round’s advertisements to reproduce Q2(b). A router advertises infinity back to its next hop, but a bad estimate can still travel around three routers. [Week 11, p. 53, Bellman–Ford](../lecture/Week11-Network.pdf#page=53) · [p. 59, update rounds](../lecture/Week11-Network.pdf#page=59) · [pp. 76–78, poisoned reverse](../lecture/Week11-Network.pdf#page=76)

## Q3

> A NAT router connects the private network 10.0.0.0/24 to the Internet using public address 203.0.113.9. Two internal hosts simultaneously open TCP connections to server 198.51.100.80, destination port 443: host A uses 10.0.0.10:50000 and host B uses 10.0.0.20:50000. The NAT assigns public source port 40001 to A and 40002 to B. Assume these are the only active mappings.
>
> (a) Write the NAT translation table. For each outgoing connection, give the source and destination IP addresses and TCP ports as seen on the public side.
>
> (b) A reply from 198.51.100.80:443 arrives at 203.0.113.9:40002. Give its source and destination IP addresses and TCP ports after inbound translation.
>
> (c) Explain why both internal hosts can use port 50000 without ambiguity, and why using the same public source port for both connections to this same server endpoint would be ambiguous. Apart from addresses and ports, identify the IPv4 and TCP header checksums that must be updated when these covered fields change.

### (a)

| Private source | Public source | Public destination |
|---|---|---|
| A (`10.0.0.10:50000`) | `203.0.113.9:40001` | `198.51.100.80:443` |
| B (`10.0.0.20:50000`) | `203.0.113.9:40002` | `198.51.100.80:443` |

### (b)

Source **`198.51.100.80:443`**, destination **`10.0.0.20:50000`**. Port 40002 selects B’s mapping.

### (c)

A and B have different private IP addresses, so both can use port 50000. With the same public port and the same server endpoint, both connections would have identical TCP four-tuples. The NAT could not tell which host should get a reply.

After rewriting the IP address and TCP port in either direction, the NAT must update both the **IPv4 header checksum** and the **TCP checksum**.

> **Review — NAT and TCP connections.** Trace the NAT example in both directions. On the way out, rewrite the source IP and port. On the way back, look up the public destination port to find the private endpoint. The TCP four-tuple explains why A and B need different public ports here. The two header diagrams show the checksums to update. [Week 10, pp. 60–61, NAT](../lecture/Week10-Network.pdf#page=60) · [Week 6, p. 50, TCP four-tuple](../lecture/Week6-Transport.pdf#page=50) · [Week 10, p. 32, IPv4 header](../lecture/Week10-Network.pdf#page=32) · [Week 8, p. 6, TCP header](../lecture/Week8-Transport%281%29.pdf#page=6)

## Q4

> A link uses cyclic redundancy checking (CRC) with data bits D = 1101011011 and generator bits G = 10011. Interpret the leftmost bit as the highest polynomial power. Use modulo-2 polynomial division: subtraction is bitwise XOR with no carries or borrows. The generator has degree 4, so append four zero bits to D to compute a four-bit remainder R, then transmit D followed by R.
>
> (a) Compute R and the complete transmitted codeword. Show the XOR division steps.
>
> (b) Verify the receiver’s check by dividing the transmitted codeword by G. Then suppose only the rightmost bit of the codeword is flipped. Give the resulting received word and division remainder, and state whether the error is detected.
>
> (c) Does a zero receiver remainder prove that no transmission error occurred? Explain using a nonzero error pattern divisible by G. No diagram is required.

### (a)

Start with $D$ followed by four zeros. At each step, align the leading 1 of $G$ with the leading 1 of the current word.

```text
11010110110000 XOR 10011000000000 = 01001110110000
01001110110000 XOR 01001100000000 = 00000010110000
00000010110000 XOR 00000010011000 = 00000000101000
00000000101000 XOR 00000000100110 = 00000000001110
```

The remainder is **`1110`**. Appending it to $D$ gives the codeword **`11010110111110`**.

### (b)

| Received word | Divisor | Modulo-2 quotient | Remainder | Receiver’s check |
|---|---|---|---|---|
| `11010110111110` (sent word) | `10011` | `1100001010` | `0000` | Passes |
| `11010110111111` (last bit flipped) | `10011` | `1100001010` | `0001` | Error detected |

### (c)

**No.** The 14-bit error pattern `00000000010011` equals $G$ with leading zeros. Both the codeword and the error pattern are divisible by $G$, so their XOR is also divisible by $G$. The bits change, but the receiver still gets remainder `0000`.

> **Review — CRC.** Week 1 lists error detection as a link-layer topic. For the calculation, use Kurose and Ross, *Computer Networking: A Top-Down Approach*, 9th ed., §6.2.3 (PDF pp. 421–423). Append four zeros, divide by XOR, and append the remainder to the original data. At the receiver, an error pattern divisible by the generator also gives a zero remainder. [Week 1, p. 23, link-layer overview](../lecture/Week1-Introduction%281%29.pdf#page=23) · [Textbook §6.2.3](../lecture/Computer%20Networking%20A%20Top-Down%20Approach%209e%20%28James%20Kurose%2C%20Keith%20Ross%29%20%28z-library.sk%2C%201lib.sk%2C%20z-lib.sk%29.pdf#page=421)

## Q5

> A single Ethernet switch has three active ports: port 1 connects host A (IP 192.0.2.10/24, MAC 02:00:00:00:00:0A); port 2 connects host B (IP 192.0.2.20/24, MAC 02:00:00:00:00:0B); port 3 connects router R (LAN IP 192.0.2.1/24, LAN MAC 02:00:00:00:00:01). R is A’s default gateway. Remote host C has IP 198.51.100.20 and is reachable through R. There is no NAT. Initially A’s ARP cache and the switch forwarding table are empty. All links are operational, no entries expire, and no unrelated frames occur. The switch learns source MAC addresses on ingress and floods broadcasts or unknown unicasts to all active ports except the ingress port.
>
> (a) A wants to send an IPv4 packet to C. Which IP address must A resolve using ARP, and why? Give the sender IP/MAC, target IP, and Ethernet destination MAC in A’s ARP request. Give the sender IP/MAC, target IP/MAC, and Ethernet destination MAC in R’s reply.
>
> (b) List the Ethernet source and destination MAC addresses and the IPv4 source and destination addresses of A’s data frame carrying the packet to C on this LAN. Explain why the Ethernet destination differs from the IPv4 destination.
>
> (c) Process these four frames in order: A’s ARP request, R’s ARP reply, A’s data frame to C, and then one frame from B to A (B already knows A’s MAC). For each frame, list its ingress port, egress port(s), and the switch table after learning its source. Use tables or text only; no drawing is required.

### (a)

A resolves **`192.0.2.1`**. C is outside A’s `192.0.2.0/24` subnet, so the first hop is the default gateway R.

| Field | A’s ARP request | R’s ARP reply |
|---|---|---|
| Sender IP | `192.0.2.10` | `192.0.2.1` |
| Sender MAC | `02:00:00:00:00:0A` | `02:00:00:00:00:01` |
| Target IP | `192.0.2.1` | `192.0.2.10` |
| Target MAC | Unknown (being requested) | `02:00:00:00:00:0A` |
| Ethernet destination MAC | `FF:FF:FF:FF:FF:FF` | `02:00:00:00:00:0A` |

### (b)

| Layer | Source | Destination |
|---|---|---|
| Ethernet | `02:00:00:00:00:0A` (A) | `02:00:00:00:00:01` (R) |
| IPv4 | `192.0.2.10` (A) | `198.51.100.20` (C) |

Ethernet delivers this frame to R on the local link. IPv4 addresses the packet to C, its final destination.

### (c)

In the switch table, A, B and R stand for their LAN MAC addresses.

| Frame | Ingress port | Egress port(s) | Switch table after learning (MAC → port) |
|---|---:|---|---|
| A’s ARP request (broadcast) | 1 | 2, 3 | A → 1 |
| R’s ARP reply to A | 3 | 1 | A → 1, R → 3 |
| A’s data frame to R for C | 1 | 3 | A → 1, R → 3 |
| B’s frame to A | 2 | 1 | A → 1, R → 3, B → 2 |

> **Review — ARP and switch learning.** Week 1 distinguishes delivery to the next hop from delivery to the final IP destination. That explains why the frame goes to R while the packet is addressed to C. The textbook shows how A learns R’s MAC by ARP. To rebuild the switch table, learn each frame’s source MAC on ingress, then look up its destination. Forward a known unicast to its port and flood a broadcast or unknown unicast to the other ports. [Week 1, p. 39, protocol stack](../lecture/Week1-Introduction%281%29.pdf#page=39) · [Textbook §6.4.1, PDF pp. 442–444](../lecture/Computer%20Networking%20A%20Top-Down%20Approach%209e%20%28James%20Kurose%2C%20Keith%20Ross%29%20%28z-library.sk%2C%201lib.sk%2C%20z-lib.sk%29.pdf#page=442) · [§6.4.3, PDF pp. 450–452](../lecture/Computer%20Networking%20A%20Top-Down%20Approach%209e%20%28James%20Kurose%2C%20Keith%20Ross%29%20%28z-library.sk%2C%201lib.sk%2C%20z-lib.sk%29.pdf#page=450)
