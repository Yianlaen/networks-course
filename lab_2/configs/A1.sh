#!/bin/sh
# Run as root inside the Alpine lab node.
set -eu

ip link set dev eth0 up
ip link set dev eth1 up
ip -4 addr replace 10.0.0.254/8 dev eth0
ip -4 addr replace 11.0.0.254/8 dev eth1
ip -6 addr replace 2026::254/64 dev eth0
ip -6 addr replace 2027::254/64 dev eth1

sysctl -w net.ipv4.ip_forward=1
sysctl -w net.ipv6.conf.all.forwarding=1
