# Validator fixtures

`p06-baseline.json` contains selected fields from P06 IT14-01 normal-state
reads on 2026-12-25. The source is the verified P06 evidence backup,
from FRRouting 10.7.1_git and Linux 6.18.58.1-microsoft-standard-WSL2,
collected using the pinned Containerlab image with Containerlab 0.83.0
and Docker 29.10.1. It retains BGP peer/socket, kernel FIB and nexthop,
EVPN route, and VXLAN FDB fields used by Validator. Service MAC addresses
are replaced consistently with locally administered addresses. Container
IDs, PIDs, management addresses, and original logs are omitted.

The tests synthesize link and address reads, route lookups, bridge port
entries, probe responses, and fault scenarios. These values test parsing
and decisions without relying on a lab. The resulting outcomes are
offline regression evidence. IT14 runtime evidence is recorded separately.
