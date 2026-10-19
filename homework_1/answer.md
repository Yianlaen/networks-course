# Computer Networking Homework 1

> Yihao Jiang

I tried to use the wording from the slides, if possible.

## Q1

The five layers from top to bottom are:

- Application: supporting network applications.
- Transport: process to process data transfer.
- Network: routing of datagrams from source to destination.
- Link: data transfer between neighboring network elements.
- Physical: bits "on the wire".

## Q2

### (i)

Packet switching: resources are used on demand; packets may wait.

Circuit switching: end-to-end resources are reserved for a call between source and destination; the rate is guaranteed.

FDM divides frequencies into narrow bands. Each connection transmits at the maximum rate of its narrow band.

TDM divides time into slots. Each connection can transmit at the maximum rate of the wider frequency band, but only during its assigned slots.

### (ii)

I do not agree. P2P peers request service from other peers, provide service in return to other peers. These are clients and servers in a session.

## Q3

- Reliable data transfer: TCP does, it assures no error, no loss or duplicates and proper order. UDP does not.
- Throughput: UDP has no congestion control, so local throughput may seem better. But no throughput is assured in TCP or UDP.
- Timing: UDP does not handshake. It also overlooks packet loss. So UDP is faster in some applications. But delay is also not assured in TCP or UDP.
- Security: TCP may be better. TLS is implemented over TCP. But no security provided by plain TCP or UDP.

## Q4

### (i)

Assume switches store and forward packets and there is no queueing delay. The end-to-end delay is:

$$
d=\sum_{i=1}^{3}\left(\frac{L}{R_i}+\frac{d_i}{s_i}\right)+2d_{\text{proc}}.
$$

Substituting the given values,

$$
d=3\times\frac{1500\,\text{bytes}\times8\,\text{bits/byte}}{2\,\text{Mbps}}+\frac{5000\,\text{km}+4000\,\text{km}+1000\,\text{km}}{2.5\times10^8\,\text{m/s}}+2\times3\,\text{ms}=64\,\text{ms}.
$$

### (ii)

Apart from the first packet, each following packet arrives $L/R$ later:

$$
d=\frac{NL}{R}+\frac{(P-1)L}{R}=(N+P-1)\frac{L}{R}.
$$

## Q5

### (a)

A packet is expected to have $(N-1)/2$ packets ahead of it, so the average queuing delay is

$$
d=\frac{(N-1)L}{2R}.
$$

### (b)

$LN/R$ seconds are just enough for the last batch to finish, so we still have

$$
d=\frac{(N-1)L}{2R}.
$$

## Q6

### (i)

**(a)** `gaia.cs.umass.edu/cs453/index.html`, from the request line and `Host` header. One cannot know it is HTTP or HTTPS.

**(b)** HTTP/1.1, from the request line.

**(c)** Persistent, from `Connection:keep-alive`.

**(d)** It cannot be determined from this HTTP message.

**(e)** Netscape 7.2, from `User-Agent`. The server can send different versions of the same object for different browser types.

### (ii)

The server creates a unique ID and a backend database entry, and sends the ID using `Set-Cookie`. The browser keeps it in its cookie file and sends it in the `Cookie` header of subsequent requests. The server uses the ID to access the database entry and record purchases.

## Q7

### (a)

The Internet delay is $d_{\text{Internet}}=3\text{ s}$, $\beta=16\text{ s}^{-1}$, and $\Delta=850{,}000\text{ bits}/(15\text{ Mbps})\approx0.056667\text{ s}$.

$$
d_{\text{total}}=d_{\text{Internet}}+\frac{\Delta}{1-\beta\Delta}=3\text{ s}+\frac{0.056667\text{ s}}{1-(16\text{ s}^{-1})(0.056667\text{ s})}\approx3.607\text{ s}.
$$

### (b)

The miss rate is $0.4$, so $\beta=0.4\times16=6.4\text{ s}^{-1}$; $d_{\text{Internet}}$ and $\Delta$ are unchanged, and the cache delay is $d_{\text{cache}}\approx0\text{ s}$.

$$
d_{\text{total}}=0.4\left(d_{\text{Internet}}+\frac{\Delta}{1-\beta\Delta}\right)+0.6d_{\text{cache}}=0.4\left(3\text{ s}+\frac{0.056667\text{ s}}{1-(6.4\text{ s}^{-1})(0.056667\text{ s})}\right)+0.6(0\text{ s})\approx1.236\text{ s}.
$$

## Q8

### (i)

The DNS delay is $\sum_{i=1}^{n}RTT_i$, TCP setup takes $RTT_0$, and the HTTP request/response takes $RTT_0$.

$$
T=\sum_{i=1}^{n}RTT_i+2RTT_0.
$$

### (ii)

**(a)** Each non-persistent connection takes $2RTT_0$.

$$
T=\sum_{i=1}^{n}RTT_i+2RTT_0+8(2RTT_0)=\sum_{i=1}^{n}RTT_i+18RTT_0.
$$

**(b)** The eight objects take $\lceil8/5\rceil=2$ batches.

$$
T=\sum_{i=1}^{n}RTT_i+2RTT_0+\left\lceil\frac{8}{5}\right\rceil(2RTT_0)=\sum_{i=1}^{n}RTT_i+6RTT_0.
$$

**(c)** The eight requests are sent without waiting for responses and take one additional $RTT_0$.

$$
T=\sum_{i=1}^{n}RTT_i+2RTT_0+RTT_0=\sum_{i=1}^{n}RTT_i+3RTT_0.
$$

## Q9

### (a)

Send to all peers simultaneously at rate $u_s/N$ each.

$u_s/N\leq d_{\min}$ satisfies every peer's download limit, and $N(u_s/N)=u_s$ satisfies the server's upload limit.

$$
T=\frac{F}{u_s/N}=\frac{NF}{u_s}.
$$

### (b)

Send to all peers simultaneously at rate $d_{\min}$ each.

Every peer supports this rate, and $u_s/N\geq d_{\min}$ gives $Nd_{\min}\leq u_s$, satisfying the server's upload limit.

$$
T=\frac{F}{d_{\min}}.
$$

### (c)

When $u_s/N\leq d_{\min}$, use scheme (a), otherwise use scheme (b), then this $\max\{\frac{NF}{u_s},\frac{F}{d_{\min}}\}$ can be achieved.

Because server needs at least $\frac{NF}{u_s}$, the slowest peer needs at least $\frac{F}{d_{\min}}$, this $\max\{\frac{NF}{u_s},\frac{F}{d_{\min}}\}$ is the minimum distribution time.