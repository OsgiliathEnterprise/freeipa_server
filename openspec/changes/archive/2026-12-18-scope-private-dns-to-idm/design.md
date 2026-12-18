# Design

## Context

systemd-resolved semantics that dictate the design (verified against `resolved.conf(5)`):

- `[Resolve] DNS=` accepts `address[:port][%iface][#SNI]` only — there is **no** per-server domain
  syntax in a global drop-in. `Domains=` is one system-wide list applied to every global server.
- Global servers are queried in parallel; **NXDOMAIN is a valid winning answer**. A public
  resolver's authoritative NXDOMAIN for a publicly registered company domain never fails over to
  the private server and is negative-cached (SOA MINIMUM). `.test` in molecule returns SERVFAIL,
  which *does* fail over — the defect is invisible in molecule and fatal in production.
- Per-server domain binding exists **only per-link**: `systemd.network` `DNS=addr~domain`, or
  NetworkManager `ipv4.dns` + `ipv4.dns-search` with `~` route-only entries.
- resolved has no RFC1918 special-casing (unlike unbound/dnsmasq), so reverse-zone queries for
  the private /24 must be routed explicitly.

## Goals / Non-Goals

**Goals**

- Single responder for the private namespace: the host's own bind, never 8.8.8.8.
- FreeIPA is the first DNS provider, particularly for `{{ company_domain }}`; Google DNS is the
  fallback for everything else — both remain configured, each in its proper lane.
- Portable across topologies/hardware: derived from facts, zero hard-coded NIC names, every
  assumption overridable at inventory level.
- Idempotent: steady-state reconverge all-changed=0; resolved restarts only on real drift.

**Non-Goals**

- DNSSEC / DNSOverTLS / `DNSStubListener` tuning (unchanged host defaults).
- Split-horizon publishing of internal records to a public zone (accepted as a complementary
  layer at the reverse proxy, out of scope here).
- Client-side (IPA client hosts) implementation — companion `tcharl.ansible_securehost` change.

## Decisions

### D1 — Per-link exclusive binding, not global route-only domains

The private zones are bound on the managed NetworkManager connection:
`ipv4.dns=<bind ip>`, `ipv4.dns-search=~<company_domain> ~<reverse>.in-addr.arpa`,
`ipv4.ignore-auto-dns=yes` (DHCP cannot inject unscoped servers onto the link).

*Alternative (rejected)*: keep the global drop-in with `Domains=~zone` + server ordering — proven
broken for publicly registered domains (the production failure), because resolved shares routing
domains across all global servers and never fails over on NXDOMAIN.

### D2 — Drop-in contributes only the public fallback

`head.conf` renders `[Resolve]` with one `DNS=` line per entry of `freeipa_server_dns_fallback`
(default `['8.8.8.8']`) and **no** `Domains=` line, no bind address. Any legacy `Domains=`/bind
`DNS=` written by previous converges is overwritten by the template (content diff → restart).

*Alternative (rejected)*: delete the drop-in and rely on DHCP-provided fallback — non-deterministic
across labs/VPNs; the fallback must be an explicit, variable contract.

### D3 — Everything derived, nothing hard-coded (portability)

- Bind IP: `freeipa_server_exposed_ip` (existing fact: `preferred_nic` or default-route interface).
- Exposed NIC: `freeipa_server_exposed_nic` (same fact set).
- Reverse zone: derived in `tasks/facts.yml` from `freeipa_server_idm_dns_cidr`, whose default is
  `freeipa_server_exposed_ip | ansible.utils.ipsubnet(24)` — the host's own /24, so a /24 flat lab,
  a routed lab, or any production subnet all work with **zero configuration**. Octet-aligned other
  prefixes are settable per inventory/host_vars.
- Connection name: auto-detected as the profile attached to the exposed NIC
  (`nmcli -g GENERAL.CONNECTION device show <nic>`); `freeipa_server_dns_connection` overrides for
  exotic setups (multi-profile devices). `freeipa_server_dns_per_link: false` opts out entirely
  (e.g. systemd-networkd-managed links) — the fallback-only drop-in still converges.

*Alternative (rejected)*: require operators to declare NIC/connection names — breaks the
"transparently on any topology" requirement.

### D4 — `community.general.nmcli` module, not raw `nmcli` shell

`state: present` + `dns4`/`dns4_search`/`dns4_ignore_auto` + `conn_reload: true`: idempotent by
construction, pushes the profile (`connection reload`) on real change only. Field lesson from the
sibling securehost validation: `state: present` alone only updates the **stored profile** —
NetworkManager keeps the running lease (DHCP resolver included) until re-activation, so the
binding task is followed by `nmcli device reapply <nic>` gated on the binding having changed
(in-place apply, no deactivate → no SSH blip; skipped in steady state). Other field lessons
applied: the device→profile query is `nmcli -g GENERAL.CONNECTION device show` (`device show`
takes section fields, not `connection.name`); never `state: absent` on an existing profile; the
module's `type` vocabulary is `ethernet`/`bridge`/…, never NM settings names like
`802-3-ethernet`.

### D5 — Ordering

`tasks/dns.yml` is included at the end of `tasks/post-install.yml` — after `ipa-server-install`
(which rewrites resolv.conf/NM DNS state) and before certificate flows of the orchestration role
run on this host. The drop-in template + resolved restart stay content-gated; the nmcli task
self-gates via module idempotence.

## Risks / Trade-offs

- **Profile rewrite on managed links** — `connection modify` on the active profile + reload briefly
  re-activates the link. Accepted: same path production already runs; DHCP lease is preserved.
- **Auto-detected connection ambiguity** (several profiles attached to one device) — resolved by
  the deterministic first match + explicit `freeipa_server_dns_connection` escape hatch.
- **`~` route-only entries in `ipv4.dns-search`** change unqualified-name lookup order — the
  previously deployed `Domains=~company_domain` had the same route-only behavior, so user-visible
  resolution semantics are preserved.
- **Fallback choice** — 8.8.8.8 default preserves the pre-existing behavior; sites with their own
  upstream set `freeipa_server_dns_fallback` (list) instead of editing templates.

## Addendum — live forensics from the orchestration parallels cycle (2026-12-16/17)

Three independent failure causes chained into the orchestration converge failure; each is now
covered by role code (tasks 1.6–1.8) and each encodes a daemon interaction lesson:

1. **NM `[global-dns]` suppresses per-connection DNS.** The IPA installer's
   `/etc/NetworkManager/conf.d/zzz-ipa.conf` carries `[main] dns=systemd-resolved` plus
   `[global-dns]`/`[global-dns-domain-*]` sections. Once any `[global-dns]` section exists, NM
   stops pushing `ipv4.dns`/`ipv4.dns-search` of individual connections to resolved: the profile
   shows the binding (`nmcli connection show`), the device never gets it. Diagnosed by storing a
   third route domain and watching resolved keep only the stale set across `reapply` AND
   disconnect/connect. Fix: remove the file (task 1.6) + gated NM restart.
2. **resolved's global pool answers reverse names with the fallback.** The installer's
   `/etc/systemd/resolved.conf.d/zzz-ipa.conf` (`Domains=~.`, `DNS=127.0.0.1`) keeps the loopback
   bind unscoped; a name matching no route domain (e.g. the raw
   `1.0.96.10.in-addr.arpa` SOA/PTR walk of `_validate_san_ips`) is answered by the public
   fallback, whose NODATA/NXDOMAIN is final (resolved does not fail over on a "valid" answer).
   Additionally, resolved caches `[Resolve]` at startup: deleting a drop-in without restarting
   leaves the old global config in force — the restart gate in task 1.6 is load-bearing.
3. **NM re-activation re-binds the firewalld zone from `connection.zone`.** `firewall-cmd
   --permanent --add-interface` bindings (routing's zone.yml) are silently lost on reapply or NM
   restart when the profile's zone is empty: the NIC lands in the default zone
   (`FedoraServer` — ssh/cockpit/dhcpv6-client only) and DNS/LDAP/Kerberos from the kube hosts
   die with "host unreachable". Fix: the binding task pins the nmcli `zone` option (→ `connection.zone`)
   to the same `firewalld_zone` routing uses (task 1.7).

Corollary used as the debugging discriminator: `dig @<bind-ip>` (direct named) is always green
while the system-resolver path fails ⇒ the defect is in routing-to-server (domains/pools/zones),
not in named's data.
