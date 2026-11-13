# Computer Networking Homework 2

## Q1

> UDP and TCP use 1s complement for their checksums. Suppose you have the following three 8-bit bytes: 01010011, 01100110, 01110100. What is the 1s complement of the sum of these 8-bit bytes? (Note that although UDP and TCP use 16-bit words in computing the checksum, for this problem you are being asked to consider 8-bit sums.) Show all work. Why is it that UDP takes the 1s complement of the sum; that is, why not just use the sum? With the 1s complement scheme, how does the receiver detect errors? Is it possible that a 1-bit error will go undetected? How about a 2-bit error?

Add the first two bytes:

```text
  01010011
+ 01100110
----------
  10111001
```

Add the third byte and wrap the carry around:

```text
  10111001
+ 01110100
----------
1 00101101

  00101101
+ 00000001
----------
  00101110
```

The 1s complement is obtained by converting all the 0s to 1s and all the 1s to 0s:

$$
\text{checksum}=\mathbf{11010001}.
$$

Taking the 1s complement makes the sum of the data and checksum **all 1s**. This lets the receiver check for a fixed all-1s result. Sending the sum itself could also work, but the receiver would need to recompute the data sum and compare it with the transmitted value.

To detect errors, the receiver adds all the 8-bit bytes, including the checksum, using the same wraparound addition. **If any bit of the result is 0, an error is detected.** Otherwise there is no error detected, though errors may still exist.

Wraparound addition can be viewed as addition modulo $2^8-1=255$, since $2^8\equiv1\pmod{255}$. A 1-bit error changes the sum by $\pm2^k$, where $0\leq k\leq7$. This is not 0 modulo 255, so **a 1-bit error cannot go undetected**.

**A 2-bit error can go undetected.** If bits of the same weight in two different bytes flip in opposite directions, the change is

$$
\Delta S=2^k-2^k\equiv0\pmod{255}.
$$

The sum modulo 255 is unchanged, so the receiver's checksum test still passes.

## Q2

> Compare GBN, SR, and TCP (no delayed ACK). Assume that the timeout values for all three protocols are sufficiently long such that 5 consecutive data segments and their corresponding ACKs can be received (if not lost in the channel) by the receiving host (Host B) and the sending host (Host A) respectively. Suppose Host A sends 5 data segments to Host B, and the 2nd segment (sent from A) is lost. In the end, all 5 data segments have been correctly received by Host B.
>
> (a) How many segments has Host A sent in total and how many ACKs has Host B sent in total? What are their sequence numbers? Answer this question for all three protocols.
>
> (b) If the timeout values for all three protocol are much longer than 5 RTT, then which protocol successfully delivers all five data segments in shortest time interval?

Assume no other segments or ACKs are lost and the sender's window allows the initial five segments. For TCP, assume B buffers out-of-order segments.

### (a)

For GBN and SR, number the segments 1 through 5.

GBN: B discards segments 3, 4, and 5 because segment 2 is missing, and sends duplicate ACKs for segment 1. When the timer expires, A retransmits segments 2 through 5.

- A sends **9 segments**, with sequence numbers: $1,2,3,4,5,2,3,4,5$.
- B sends **8 ACKs**, with ACK numbers: $1,1,1,1,2,3,4,5$.

SR: B buffers segments 3, 4, and 5 and individually acknowledges them. A retransmits only segment 2 when its timer expires.

- A sends **6 segments**, with sequence numbers: $1,2,3,4,5,2$.
- B sends **5 ACKs**, with ACK numbers: $1,3,4,5,2$.

TCP: TCP numbers bytes rather than segments. Let $s_i$ be the first byte's sequence number in segment $i$, and let $e$ be the sequence number immediately after the last byte in segment 5.

B acknowledges segment 1 with ACK $s_2$. Each of segments 3, 4, and 5 produces another ACK $s_2$. After three duplicate ACKs, A fast retransmits segment 2. B then has all five segments and sends cumulative ACK $e$.

- A sends **6 segments**, with sequence numbers: $s_1,s_2,s_3,s_4,s_5,s_2$.
- B sends **5 ACKs**, with ACK numbers: $s_2,s_2,s_2,s_2,e$.

For example, if the first byte is numbered 1 and each segment contains $L$ bytes, then $s_i=1+(i-1)L$ and $e=1+5L$.

### (b)

**TCP delivers all five segments in the shortest time.** It fast retransmits segment 2 after three duplicate ACKs, without waiting for a timeout. GBN and SR must wait for their much longer timers to expire.

## Q3

> After a TCP retransmission timeout expires, the sender doubles its retransmission timeout interval before the next timeout-driven retry. Why does TCP also need window-based congestion control in addition to this timeout-backoff mechanism? Explain what each mechanism controls and why timeout backoff alone is insufficient during normal data transmission. Answer in words; no diagram is required.

TCP needs window-based congestion control because **relying on timeout backoff alone can leave data delivery stalled** while the sender waits longer and longer to retry lost packets. It needs to adjust normal transmission to reduce the congestion causing those losses.

The two mechanisms control different things:

- Timeout backoff controls **how long the sender waits before another timeout-driven retry**. Doubling the interval makes repeated retries less frequent.
- Window-based congestion control limits **the amount of sent but not yet acknowledged data**. TCP increases the congestion window when new data is acknowledged and reduces it when loss indicates congestion.

Timeout backoff alone is insufficient during normal transmission because **it does not limit new traffic while ACKs keep arriving**. For example, if senders keep sending faster than a bottleneck link can forward, its queue fills and packets are dropped. If a missing segment is not recovered by fast retransmit, later bytes cannot be delivered in order until a timeout-driven retransmission succeeds. If retries are also lost, the growing timeout intervals prolong the stall. Window-based congestion control reduces the congestion window when congestion is detected, limiting further sending and helping avoid repeated overload.

## Q4

> (i) Suppose Host A sends two TCP segments back to back to Host B over a TCP connection. The first segment has sequence number 90; the second has sequence number 110.
>
> (a) How much data is in the first segment?
>
> (b) Suppose that the first segment is lost but the second segment arrives at B. In the acknowledgment that Host B sends to Host A, what will be the acknowledgment number?
>
> (ii) For data sent from A to B, define SendBase as the sequence number of the earliest byte for which A has not yet received a cumulative acknowledgment, and LastByteRcvd as the highest byte sequence number received into the buffer at B, including out-of-order data. Use unwrapped byte sequence numbers, ignoring sequence-number wraparound. What relationship must hold between SendBase and LastByteRcvd? Is equality always guaranteed? Explain how acknowledgment timing and gaps in received data affect the relationship.

### (i)

(a) The first segment contains **20 bytes**:

$$
110-90=20\text{ bytes}.
$$

(b) The acknowledgment number is **90**, the sequence number of the next expected byte. Receiving the second segment does not fill the gap left by the first.

### (ii)

The guaranteed relationship is

$$
\boldsymbol{\text{SendBase}\leq\text{LastByteRcvd}+1}.
$$

Equality is **not always guaranteed**.

Acknowledgment timing and gaps affect the relationship:

- Acknowledgment timing: B receives bytes 90–109 and sends ACK 110. Before the ACK reaches A, SendBase is still 90 and LastByteRcvd is 109, so $90<109+1$. After the ACK arrives, SendBase becomes 110, so $110=109+1$.
- Gaps in received data: Bytes 90–109 are lost, but B receives and buffers bytes 110–129. B sends ACK 90 for the missing data. SendBase stays 90 while LastByteRcvd becomes 129, so $90<129+1$ even after the ACK arrives.

## Q5

> Consider sending a large file from a host to another over a TCP connection that has no loss.
>
> (a) Suppose TCP uses AIMD for its congestion control without slow start. Assuming cwnd increases by 1 MSS every time a batch of ACKs is received and assuming approximately constant round-trip times, how long does it take for cwnd increase from 6 MSS to 12 MSS (assuming no loss events)?
>
> (b) What is the average throughout (in terms of MSS and RTT) for this connection up through time = 6 RTT?

### (a)

It takes **6 RTT**. The congestion window increases by 1 MSS every RTT, so

$$
T=\frac{12\text{ MSS}-6\text{ MSS}}{1\text{ MSS}}\,RTT=6RTT.
$$

### (b)

The average throughput is **$8.5\text{ MSS}/RTT$**. Starting at time 0 with $cwnd=6\text{ MSS}$, the six batches contain $6,7,8,9,10,11$ MSS:

$$
\text{Average throughput}=\frac{(6+7+8+9+10+11)\text{ MSS}}{6RTT}=8.5\frac{\text{MSS}}{RTT}.
$$

The window reaches 12 MSS at time $6RTT$, for the next batch, so that batch is not included.

## Source notes

Page numbers below refer to PDF pages.

- Q1: Week 6, pages 63–66, for 1s complement, wraparound addition, receiver checking, and undetected bit changes. The modulo-255 explanation is an additional mathematical interpretation suggested by the user.
- Q2: Week 7, pages 37–47, for GBN and SR; Week 8, pages 7, 21, and 23, for TCP byte numbering, cumulative ACKs, and fast retransmit. TCP's out-of-order buffering is an explicit assumption; the slides leave this choice to the implementation.
- Q3: Week 8, pages 22 and 59–62, for timeout backoff, the congestion window, and sending rate; pages 7 and 23 for in-order delivery and fast retransmit. The congestion-and-stall example is an illustration derived from these rules.
- Q4: Week 8, pages 7–8 and 29, for byte numbering, cumulative ACKs, and LastByteRcvd. The inequality follows from these rules and the definitions in the question.
- Q5: Week 8, pages 60, 62, and 68, for the window/RTT model and additive increase. The calculation follows the question's batch-by-batch model.
