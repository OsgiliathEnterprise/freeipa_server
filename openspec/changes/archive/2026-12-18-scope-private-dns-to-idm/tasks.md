# Tasks

## 1. Role code

- [x] 1.1 `defaults/main.yml`: add `freeipa_server_dns_fallback` (default `['8.8.8.8']`),
      `freeipa_server_dns_per_link` (default `true`), `freeipa_server_dns_connection`
      (default `''` = auto); document `freeipa_server_idm_dns_cidr` as the reverse-network override.
- [x] 1.2 `tasks/facts.yml`: derive `freeipa_server_dns_reverse_zone` from
      `freeipa_server_idm_dns_cidr` (reversed octet prefix + `.in-addr.arpa`) as a dedicated
      `set_fact` task after the IDM facts (never inside the same `set_fact` — sibling facts are
      not visible mid-task).
- [x] 1.3 `templates/systemd-resolved.conf.d/head.j2`: public-fallback-only render — `[Resolve]`
      with one `DNS=` line per `freeipa_server_dns_fallback` entry, no `Domains=`, no bind address.
- [x] 1.4 New `tasks/dns.yml`: ensure `resolved.conf.d` dir; render head.j2 + content-gated
      resolved restart; auto-detect the connection on the exposed NIC
      (`nmcli -g GENERAL.CONNECTION device show <nic>`, `freeipa_server_dns_connection` override);
      `community.general.nmcli` `state: present` with `dns4`/`dns4_search` (route-only `~` zones) /
      `dns4_ignore_auto` + `conn_reload: true`, plus a change-gated `nmcli device reapply <nic>` so
      the running lease picks the profile up in place; skip the link half when
      `freeipa_server_dns_per_link` is false.
- [x] 1.5 `tasks/post-install.yml`: replace the drop-in + restart tasks with
      `include_tasks: dns.yml` (keeps ordering after `ipa-server-install`).
- [x] 1.6 `tasks/dns.yml`: remove the IPA installer own-DNS take-over artifacts, each removal
      gated to a daemon restart (resolved caches `[Resolve]` at startup; NM loads `[global-dns]`
      at startup). Root cause of the orchestration-cycle failure: with `zzz-ipa.conf` present,
      NM's `[global-dns]` sections silently suppress per-connection `dns4`/`dns4_search` pushes
      (the link binding never reaches a running device beyond its initial state) and resolved's
      `Domains=~.` + `DNS=127.0.0.1` puts the loopback bind unscoped into the global pool, where
      the fallback's NXDOMAIN/NODATA wins for the kubernetes service reverse zone → ipacert dies
      with "IP address in subjectAltName ... does not have PTR record". Live-proven on the
      `tcharl.ansible_orchestration` parallels VMs (all three route domains registered after the
      removals + resolved restart; SOA/PTR green; cert-request issued).
- [x] 1.7 `tasks/dns.yml` binding task: pin `zone: "{{ firewalld_zone }}"` on the managed
      connection (`community.general.nmcli` option `zone` → `connection.zone`).
      Root cause of the master→idm port-53 blockage: any NM re-activation re-binds
      the interface's firewalld zone from `connection.zone` — empty value lands the NIC in the
      default zone (`FedoraServer`), clobbering routing's `firewall-cmd --permanent --add-interface`
      binding. Same zone value routing uses, so the profile now carries the truth. Live-proven
      (NIC stayed in `internal` across NM restart + device bounce; master dig/kinit green;
      cold orchestration cycle: `connection.zone:internal` provisioned by the role, 77/77 verify).
- [x] 1.8 `defaults/main.yml` + binding task: `freeipa_server_dns_extra_domains` (default `[]`)
      appended route-only ("~"-normalized) to `dns4_search` — lets consumers of this host's bind
      attach further private namespaces (kubernetes service reverse zone, set by
      `tcharl.ansible_orchestration` defaults + inventory/scenario group_vars). Live-proven
      (cold orchestration cycle: idm link carries all three route domains, role-only state).

## 2. Tests

- [x] 2.1 `molecule/default/tests/test_default.py`: replace the three `head.conf` legacy assertions
      (two-nameservers / global bind-scoped `Domains=` / fallback) with: fallback-only head.conf
      (single `DNS=8.8.8.8`, no `Domains=`, no bind IP) and per-link binding on the connection
      attached to the exposed NIC (`ipv4.dns` = host bind IP, `ipv4.dns-search` carries
      `~<company_domain>` and `~<reverse>.in-addr.arpa`, `ignore-auto-dns: yes`).
      Device/profile names discovered at runtime — no hard-coded NIC.

- [x] 2.2 `molecule/default/tests/test_default.py`: add **live-state** assertions via
      `resolvectl status` — profile-only tests missed the trailing-whitespace defect class
      (profile correct, running daemon stale). Assertions must be **scoped**: bound link DNS ==
      `[<idm-ip>]` exactly; bound link domains == the `~` route domains actually configured
      (company domain + host reverse + service reverse); global/default section contains the
      public fallback and carries **no** `~` route domain. Do NOT assert an exact global DNS
      set — the NAT NIC's DHCP resolver legitimately joins the default pool (containment check
      only, or a correct system fails the test). (Implemented as
      `test_resolved_live_state_scoped`. Proof: parse + assertions replayed verbatim against
      live `resolvectl dns/domain/status` captured from the green-cycle parallels idm — all
      PASS — which also caught and fixed the parser (Fedora renders
      `Link <n> (<dev>): <values>` inline behind the `Link ` header). Live state confirmed
      scoped: link enp0s5 = `[10.211.55.161]` + exactly the three `~` domains; global =
      `8.8.8.8` only, no `~` in global.)
- [x] 2.3 `molecule/default/tests/test_default.py`: delete the dead positional
      `assert lines[2] == 'yes'` (~L205) — positional parse never exercised; the link-side
      `ignore-auto-dns` coverage is owned by the 2.2 live assertions instead.

## 3. Validation

- [x] 3.1 Full cycle macOS→`parallels`: `test-exec-monorepo` (destroy on failure → retry once);
      steady-state re-converge all-changed=0 with zero resolved restarts; destroy after green.
      (Run 9 green: 19/19 verify, DNS tasks all `changed=0`, no resolved restart; the only
      reconverge changes are two upstream `freeipa.ansible_freeipa.ipaserver` read-only
      `firewall-cmd --info-zone` probes missing `changed_when` upstream. The change-gated
      `nmcli device reapply` task was added after run 9, proven live on the securehost client
      cycle (`Connection successfully reapplied`, link switched to the IDM resolver with
      route-only search domains); its server-side exercise happens on the `idm` host of the
      `tcharl.ansible_orchestration` parallels cycle, which runs this role from the monorepo.
      Tasks 1.6–1.8 were added after run 9 from the orchestration-cycle forensics and ride the
      orchestration parallels cycle for full-cycle evidence.)

## 4. Binding-task hardening (post-review, 2026-12-17)

- [x] 4.1 `tasks/dns.yml` binding task: add `dns6_ignore_auto: true` next to `dns4_ignore_auto`
      (exposed by the installed `community.general.nmcli`; maps to `ipv6.ignore-auto-dns`) —
      DHCPv6 otherwise injects unscoped resolvers into the bound link, the v6 twin of the leak
      `dns4_ignore_auto` closes on v4. Lint does not validate module params against the
      collection: verify once on a live device (`nmcli -f ipv6.ignore-auto-dns connection show`).
      (Live-proven on the green-cycle idm: `nmcli -g ipv6.ignore-auto-dns connection show
      enp0s5` = `yes` — the module accepted and stored the param; `ipv4.ignore-auto-dns` =
      `yes` likewise, and no DHCP resolver reached the bound link.)
- [x] 4.2 `tasks/dns.yml` `dns4_search` build: sanitize the entry list —
      `map('trim') | reject('equalto','') |` `~`-normalize `| reject('equalto','~') | unique`.
      An empty/whitespace entry normalizes to a bare `~` = route-only root zone —
      **wildcard-poison**: every query, public namespaces included, is routed to this host's DNS
      (not merely idempotence churn). Also dedups `freeipa_server_dns_extra_domains` overlap.
      Mirror of the `tcharl.ansible_securehost` change's 5.1–5.2. (Proof: adversarial render
      of the exact expression — mixed empty/whitespace/bare-`~`/untrimmed/unnormalized inputs
      yield a sanitized list with no bare `~` and dedup applied; the live green cycle carries
      exactly the three route domains on the idm link, no root zone.)
