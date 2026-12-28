# CAN bus deadline rehearsal

An electronics engineer changing a telemetry transmit period needs to account for the frame already on the wire. In this synthetic 500 kbit/s schedule, frame `0x10` takes at most 270 µs by itself. A lower priority frame can occupy another 270 µs before arbitration, putting its 500 µs deadline outside the proved bound. Frame `0x200` stays within its 1,200 µs deadline at a bound of 1,080 µs.

```sh
python3 deadlines.py synthetic.json
python3 -m unittest -v
```

The first command emits the evidence for all three frames and exits 1. Exit 0 means the model proves every deadline. Exit 2 means invalid input.

## Compare configured bit rates

```sh
python3 deadlines.py synthetic.json --candidate-bitrate 500000 --candidate-bitrate 750000 --candidate-bitrate 1000000
```

The report identifies 750 kbit/s as the lowest of those candidates that passes the model. The list includes the failing IDs for each distinct rate. The exit status still reflects the 500 kbit/s baseline. Supply only candidate rates that your setup is capable of, and use the report for an offline comparison.

## Model

The input lists unique 11-bit identifiers, payload bytes (0–8), minimum interarrival periods and deadlines in whole microseconds. A smaller identifier wins arbitration. Each deadline must be at most its period. The calculation adds maximum frame stuffing and intermission, then bounds the time spent waiting for the wire. At each iteration it counts higher priority releases during that wait, with one bit of extra time at the arbitration boundary. The queueing calculation takes the larger of direct blocking by a lower priority frame and the transmission time of a preceding instance of the target frame. This includes the push-through term in the [revised sufficient test by Davis et al.](https://link.springer.com/article/10.1007/s11241-007-9012-7). The calculation ends at a fixed point or when the deadline has already been exceeded. Internal arithmetic stays exact in units derived from the bit rate and the displayed duration rounds up.

This is a conservative proof for a fixed-priority, error-free Classical CAN bus with zero release jitter and priority-aware transmit queues. The bound includes an entire intermission after the target frame. The model excludes CAN FD, extended IDs, error recovery, gateway delays, and application response time. An unproven result identifies a schedule for further investigation. A modelled bound needs a representative bench trace and the actual hardware configuration before it can inform real release decisions.

For an interview, compare the 270 µs frame time with the 540 µs response estimate and explain why winning the next arbitration and preempting an in-flight frame are different. All inputs are synthetic and this student project was developed with AI assistance.
