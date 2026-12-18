# Resolved DNS Scoping

## Purpose

Defines how the FreeIPA server host scopes private DNS resolution: the host's own IPA-DNS (bind)
server is the exclusive responder for the company domain and its private reverse zone, reached
through a per-link NetworkManager binding, while the systemd-resolved drop-in contributes only a
public fallback for everything else.

## Requirements

### Requirement: Private namespaces resolve exclusively via the host's own bind

The FreeIPA server host SHALL route lookups for the company domain and the private subnet's
reverse zone **exclusively** to its own IPA-DNS (bind) server. The public fallback resolver MUST
NEVER be a candidate for the private namespaces: systemd-resolved assigns `resolved.conf.d`
routing domains to every global server, so a global `Domains=` entry alongside the public
`DNS=` fallback is forbidden — when the company domain is publicly registered the public resolver
answers with a valid NXDOMAIN and no failover to bind occurs (the production failure mode).

Because `resolved.conf.d` drop-ins cannot express per-server scoping, scoping SHALL be achieved
through per-link configuration: the managed NetworkManager connection carries `ipv4.dns` set to
the server's bind address, `ipv4.dns-search` carrying `~<company_domain>` and
`~<reversed-zone>.in-addr.arpa` (route-only), and `ipv4.ignore-auto-dns` enabled — persisted in
the connection profile (surviving reapply, firewalld reload, and reboot).

#### Scenario: Resolver binds the private zones to bind only

- **WHEN** a test runs `resolvectl status` on the converged idm host
- **THEN** the company domain and the private reverse zone appear bound to the link served by the
  bind IP, and neither namespace appears against the public fallback server

#### Scenario: Profile carries the binding

- **WHEN** a test inspects the NetworkManager connection attached to the exposed NIC
- **THEN** `ipv4.dns` is the bind IP, `ipv4.dns-search` carries the `~`-scoped company domain and
  reverse zone, and `ipv4.ignore-auto-dns` is `yes`

### Requirement: Global drop-in contributes only the public fallback

The `/etc/systemd/resolved.conf.d/head.conf` drop-in SHALL contribute only the public fallback:
one `DNS=` line per entry of `freeipa_server_dns_fallback` (default: the single address
`8.8.8.8`), **no** `Domains=` line, and no bind address. Queries outside the private namespaces
SHALL fall through to it; internet resolution and public reverse lookups MUST NOT be affected by
the private link's route-only entries.

#### Scenario: head.conf is public-fallback-only

- **WHEN** a test inspects `/etc/systemd/resolved.conf.d/head.conf` on the idm host
- **THEN** it contains exactly the `DNS=` lines for the fallback server(s) and no `Domains=` line
  and no bind address

#### Scenario: Legacy global-domains drop-in is superseded

- **WHEN** the role converges on a host still carrying the previously deployed head.conf with the
  global `Domains=` line and the bind `DNS=` entry
- **THEN** the template rewrites head.conf to the public-fallback-only content and resolved is
  restarted exactly once for that transition

#### Scenario: Public hostname resolves via fallback

- **WHEN** the idm host resolves a public hostname (e.g. `example.com`)
- **THEN** the query is answered through the public fallback resolver

### Requirement: Scoping configuration is topology-portable

The binding SHALL be derived entirely from host state — the bind IP and NIC from the existing
exposed-IP/interface facts (`preferred_nic` or the default route), the reverse zone from the
`freeipa_server_idm_dns_cidr` default (`/24` of the exposed IP) — so a different host, NIC name,
or subnet converges **without any extra configuration**. Each derivation SHALL have an explicit
override for topologies the defaults cannot serve: `freeipa_server_dns_connection` (profile name
when auto-detection against the exposed NIC is ambiguous), `freeipa_server_idm_dns_cidr`
(octet-aligned private network), `freeipa_server_dns_fallback` (non-Google upstream), and
`freeipa_server_dns_per_link: false` (link managed by something other than NetworkManager —
the fallback-only drop-in still converges). No interface or connection name SHALL be hard-coded
in the role.

#### Scenario: Foreign hardware converges transparently

- **WHEN** the role converges on a host whose NIC is named differently (e.g. `ens3`, `bridge_enp5s0`)
  on a different /24, with no DNS variables set beyond `company_domain`
- **THEN** the binding lands on that host's actual connection with the correct bind IP and its own
  /24 reverse zone, with no operator-provided NIC or connection name

#### Scenario: Overrides retarget the binding

- **WHEN** an inventory sets `freeipa_server_idm_dns_cidr` to another octet-aligned network and
  `freeipa_server_dns_connection` to a named profile
- **THEN** the route-only reverse zone matches that network and the binding is applied to that
  profile instead of the auto-detected one

### Requirement: Scoping is persistent and content-gated

The per-link configuration and the drop-in SHALL be converged idempotently: re-running the role
against an already-scoped host changes neither and restarts systemd-resolved zero times; a change
to the private CIDR, the company domain, or the fallback list updates the affected artifacts and
restarts resolved at most once. The profile push SHALL reload/reapply the connection only on
actual change.

#### Scenario: Re-convergence is a no-op

- **WHEN** the role is re-converged on an already-scoped host
- **THEN** the drop-in and the NetworkManager connection report unchanged and systemd-resolved is
  not restarted

#### Scenario: Variable change updates once

- **WHEN** `freeipa_server_idm_dns_cidr` changes between runs
- **THEN** the reverse zone in the link's `dns-search` matches the new network and resolved is
  restarted at most once
