# Computer Networking Homework 1

> Yihao Jiang

I try to use the wording from the slides, if possible.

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
- Throughput: UDP is better, with no congestion control. But this metric actually depends on other layers.
- Timing: UDP is better because it tolerates packet loss. But latency optimization still depends on other layers.
- Security: Neither. It is implemented in application layer via TLS.

## Q4

### (i)

With store-and-forward switching, each of the three links adds transmission delay $L/R_i$ and propagation delay $d_i/s_i$. Each of the two switches adds $d_{\text{proc}}$. With no queuing delay,

$$
d_{\text{end-end}}=\sum_{i=1}^{3}\left(\frac{L}{R_i}+\frac{d_i}{s_i}\right)+2d_{\text{proc}}.
$$

For $L=1500\times8=12{,}000$ bits, each transmission takes $12{,}000/(2\times10^6)=6$ ms. Total propagation delay is

$$
\frac{(5000+4000+1000)\times10^3}{2.5\times10^8}=40\text{ ms}.
$$

Thus,

$$
d_{\text{end-end}}=3\times6+40+2\times3=\boxed{64\text{ ms}}.
$$

### (ii)

Ignoring propagation and processing delays as in the given formula, the first packet takes $NL/R$. Each link takes $L/R$ to transmit a packet, so each following packet arrives $L/R$ later:

$$
d_{\text{total}}=\frac{NL}{R}+(P-1)\frac{L}{R}=\boxed{(N+P-1)\frac{L}{R}}.
$$

## Q5

### (a)

Each transmission takes $L/R$ seconds. The packets wait for $0,1,\ldots,N-1$ preceding transmissions, respectively, so their average queuing delay is

$$
\overline{d}_{\text{queue}}=\frac{1}{N}\sum_{k=0}^{N-1}\frac{kL}{R}=\boxed{\frac{(N-1)L}{2R}}.
$$

### (b)

Each batch finishes transmission in $NL/R$ seconds, exactly when the next batch arrives. The waiting times repeat, so the average remains $\boxed{(N-1)L/(2R)}$.

## Q6

### (i)

**(a)** `http://gaia.cs.umass.edu/cs453/index.html`, from `Host: gaia.cs.umass.edu` and the request path `/cs453/index.html`.

**(b)** HTTP/1.1, from the request line.

**(c)** Persistent, from `Connection:keep-alive`.

**(d)** Cannot be determined from the HTTP message; the source IP address is in the IP header.

**(e)** Netscape 7.2, from `Netscape/7.2` in `User-Agent`. The server can send different versions of the same object for different browser types.

### (ii)

The server creates a unique ID and a backend database entry, and sends the ID using `Set-Cookie`. The browser keeps it in its cookie file and sends it in the `Cookie` header of subsequent requests. The server uses the ID to access the database entry and record purchases.

## Q7

Using the homework's 15 Mbps access link, the transmission time per object is

$$
\Delta=\frac{850{,}000}{15\times10^6}\approx0.056667\text{ s}.
$$

Response time is the 3-second Internet delay plus access delay $\Delta/(1-\Delta\beta)$; LAN delay is neglected.

### (a)

With $\beta=16$ objects/s,

$$
d_{\text{total}}=3+\frac{\Delta}{1-16\Delta}\approx\boxed{3.607\text{ s}}.
$$

### (b)

40% of requests are satisfied at origin servers; 60% are satisfied at the cache. Thus, $\beta=0.4\times16=6.4$ objects/s, and

$$
d_{\text{total}}=0.4\left(3+\frac{\Delta}{1-6.4\Delta}\right)+0.6(0)
\approx\boxed{1.236\text{ s}}.
$$

## Q8

Let $D_{\text{DNS}}=\sum_{i=1}^{n}RTT_i$.

### (i)

One RTT initiates the TCP connection; one RTT carries the HTTP request and response. Including DNS lookup,

$$
\boxed{T=D_{\text{DNS}}+2RTT_0}.
$$

### (ii)

The base HTML takes $D_{\text{DNS}}+2RTT_0$. The eight referenced objects are then requested from the same server.

**(a)** Non-persistent HTTP requires two RTTs per object:

$$
T=D_{\text{DNS}}+2RTT_0+8(2RTT_0)=\boxed{D_{\text{DNS}}+18RTT_0}.
$$

**(b)** Five parallel connections give two batches: five objects, then three:

$$
T=D_{\text{DNS}}+2RTT_0+2(2RTT_0)=\boxed{D_{\text{DNS}}+6RTT_0}.
$$

**(c)** The server leaves the connection open. With pipelining, the client sends all eight requests without waiting for individual responses, taking one additional RTT:

$$
T=D_{\text{DNS}}+2RTT_0+RTT_0=\boxed{D_{\text{DNS}}+3RTT_0}.
$$

## Q9

### (a)

Send to all peers simultaneously at rate $u_s/N$ each. Since $u_s/N\leq d_{\min}$ and the total rate is $N(u_s/N)=u_s$, this is feasible:

$$
T=\frac{F}{u_s/N}=\boxed{\frac{NF}{u_s}}.
$$

### (b)

Send to all peers simultaneously at rate $d_{\min}$ each. Every peer supports this rate, and $u_s/N\geq d_{\min}$ gives $Nd_{\min}\leq u_s$:

$$
T=\boxed{\frac{F}{d_{\min}}}.
$$

### (c)

Server transmission: uploading $N$ file copies takes at least $NF/u_s$.

Client download: the slowest peer takes at least $F/d_{\min}$.

Both bounds must hold. In (a), $NF/u_s\geq F/d_{\min}$; in (b), the inequality is reversed. Each scheme achieves the larger bound, so

$$
\boxed{T_{\min}=\max\left\{\frac{NF}{u_s},\frac{F}{d_{\min}}\right\}}.
$$
