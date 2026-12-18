# Proposal

## Why

The idm host's drop-in (`Post_Install | add internal domain dns`) writes a **global** `[Resolve]`
block: `DNS=<own bind ip>` + `DNS=8.8.8.8` + `Domains=~<company_domain> ~<reverse>.in-addr.arpa`.
A `resolved.conf.d` drop-in cannot bind a domain to one server — every global `DNS=` server shares
the single system-wide `Domains=` list — and systemd-resolved queries global servers in parallel
and treats a public resolver's NXDOMAIN as a valid winning answer (no failover; cached to the SOA
MINIMUM). With a publicly registered company domain (production `osgiliath.net`) the public
resolver therefore shadows the private zone: IPA's `_validate_san_ips` SOA walk climbs to `.` and
every certificate request dies with "IP SAN unreachable". Molecule hides this because `.test` is
unregistered and yields SERVFAIL, which does trigger failover.

## What Changes

- **BREAKING** (resolver contract): the private namespace (company domain + private reverse zone)
  is served by the host's own IPA-DNS (bind) server **only**. The public resolver is never a
  candidate for it.
- The binding moves to the only mechanism that can express it: **per-link** NetworkManager
  configuration — `ipv4.dns` = the server's bind IP, `ipv4.dns-search` = route-only
  (`~`-prefixed) private zones, `ipv4.ignore-auto-dns` = yes — persisted in the connection profile.
- `/etc/systemd/resolved.conf.d/head.conf` becomes public-fallback-only: `DNS=` lines from
  `freeipa_server_dns_fallback` (default `8.8.8.8`) and **nothing else** — no `Domains=`, no bind
  address.
- The binding is **hardware-independent**: NIC, bind IP and reverse zone are derived from host
  facts (`preferred_nic`/default route, `freeipa_server_exposed_ip`, `freeipa_server_idm_dns_cidr`);
  no interface name is hard-coded in the role. Everything remains overridable:
  `freeipa_server_dns_connection` (profile name), `freeipa_server_idm_dns_cidr` (reverse network),
  `freeipa_server_dns_per_link` (opt out), `freeipa_server_dns_fallback` (public resolver(s)).
- Content-gated convergence: systemd-resolved restarts only when the drop-in changes; the profile
  push reloads/reapplies the connection only when it differs (all-changed=0 on re-converge).

## Impact

- Affected specs: `resolved-dns-scoping` (new capability, server side of the shared contract)
- Affected code: `tasks/post-install.yml`, `tasks/dns.yml` (new), `tasks/facts.yml`,
  `defaults/main.yml`, `templates/systemd-resolved.conf.d/head.j2`,
  `molecule/default/tests/test_default.py`
- Companion changes: `tcharl.ansible_securehost/scope-private-dns-to-idm` (client side),
  `tcharl.ansible_orchestration/harden-join-gate-and-dns-contract` (cross-host contract + join gate)
