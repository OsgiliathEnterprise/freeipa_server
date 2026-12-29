"""Role testing files using testinfra."""

import re


def test_directory_running(host):
    with host.sudo():
        command = r"""set -o pipefail && echo '123ADMin'| \
        kinit admin > /dev/null && \
        ipactl status | \
        grep -c 'Directory Service: RUNNING'"""
        cmd = host.run(command)
    assert '1' in cmd.stdout


def test_krb5kdc_running(host):
    with host.sudo():
        command = r"""set -o pipefail && echo '123ADMin'| \
        kinit admin > /dev/null && \
        ipactl status | \
        grep -c 'krb5kdc Service: RUNNING'"""
        cmd = host.run(command)
    assert '1' in cmd.stdout


def test_kadmin_running(host):
    command = r"""set -o pipefail && echo '123ADMin'| \
    kinit admin > /dev/null && \
    ipactl status | \
    grep -c 'kadmin Service: RUNNING'"""
    with host.sudo():
        cmd = host.run(command)
    assert '1' in cmd.stdout


def test_dns_running(host):
    command = r"""set -o pipefail && echo '123ADMin'| \
    kinit admin > /dev/null && \
    ipactl status | \
    grep -c 'named Service: RUNNING'"""
    with host.sudo():
        cmd = host.run(command)
    assert '1' in cmd.stdout


def test_https_running(host):
    command = r"""set -o pipefail && echo '123ADMin'| \
    kinit admin > /dev/null && \
    ipactl status | \
    grep -c 'httpd Service: RUNNING'"""
    with host.sudo():
        cmd = host.run(command)
    assert '1' in cmd.stdout


def test_custodia_running(host):
    command = r"""set -o pipefail && echo '123ADMin'| \
    kinit admin > /dev/null && \
    ipactl status | \
    grep -c 'ipa-custodia Service: RUNNING'"""
    with host.sudo():
        cmd = host.run(command)
    assert '1' in cmd.stdout


def test_pki_running(host):
    command = r"""set -o pipefail && echo '123ADMin'| \
    kinit admin > /dev/null && \
    ipactl status | \
    grep -c 'pki-tomcatd Service: RUNNING'"""
    with host.sudo():
        cmd = host.run(command)
    assert '1' in cmd.stdout


def test_otp_running(host):
    command = r"""set -o pipefail && echo '123ADMin'| \
    kinit admin > /dev/null && \
    ipactl status | \
    grep -c 'ipa-otpd Service: RUNNING'"""
    with host.sudo():
        cmd = host.run(command)
    assert '1' in cmd.stdout


def test_dnskey_running(host):
    command = r"""set -o pipefail && echo '123ADMin'| \
    kinit admin > /dev/null && \
    ipactl status | \
    grep -c 'ipa-dnskeysyncd Service: RUNNING'"""
    with host.sudo():
        cmd = host.run(command)
    assert '1' in cmd.stdout


def test_ipa_ldap_opened_in_firewall(host):
    command = r"""set -o pipefail && \
    firewall-cmd --list-services --zone=internal | \
    grep -c 'freeipa-ldap'"""
    with host.sudo():
        cmd = host.run(command)
    assert '1' in cmd.stdout


def test_ipa_ldaps_opened_in_firewall(host):
    command = r"""set -o pipefail && \
    firewall-cmd --list-services --zone=internal | \
    grep -c 'freeipa-ldaps'"""
    with host.sudo():
        cmd = host.run(command)
    assert '1' in cmd.stdout


def test_ipa_https_opened_in_firewall(host):
    command = r"""set -o pipefail && \
    firewall-cmd --list-services --zone=internal | \
    grep -c 'https'"""
    with host.sudo():
        cmd = host.run(command)
    assert '1' in cmd.stdout


def test_ipa_dns_opened_in_firewall(host):
    command = r"""set -o pipefail && \
    firewall-cmd --list-services --zone=internal | \
    grep -c 'dns'"""
    with host.sudo():
        cmd = host.run(command)
    assert '1' in cmd.stdout


def test_user_exists(host):
    command = r"""set -o pipefail && echo '123ADMin'| \
    kinit admin > /dev/null && \
    ipa user-find admin | \
    grep -c 'Last name: Administrator'"""
    with host.sudo():
        cmd = host.run(command)
    assert '1' in cmd.stdout


def test_acme_enabled(host):
    command = r"""set -o pipefail && echo '123ADMin'| \
    kinit admin > /dev/null && \
    ipa-acme-manage status | \
    grep -c 'ACME is enabled'"""
    with host.sudo():
        cmd = host.run(command)
    assert '1' in cmd.stdout


def test_https_opened_in_firewall(host):
    command = r"""set -o pipefail && \
    firewall-cmd --list-services --zone=internal | \
    grep -c 'https'"""
    with host.sudo():
        cmd = host.run(command)
    assert '1' in cmd.stdout


def test_client_reach_idm(host):
    inv_host = host.ansible.get_variables()["inventory_hostname"]
    domain = inv_host.split(".", 1)[1]
    command = f"resolvectl status | grep -c '{domain}'"
    with host.sudo():
        cmd = host.run(command)
    assert '1' in cmd.stdout


def test_resolved_head_conf_public_fallback_only(host):
    # Contract (openspec scope-private-dns-to-idm): the global drop-in carries
    # ONLY the public fallback — one DNS= line, no Domains=, no bind address.
    # The private zones live on the link.
    with host.sudo():
        conf = '/etc/systemd/resolved.conf.d/head.conf'
        content = host.file(conf).content.decode()
    dns_lines = [ln.strip() for ln in content.splitlines()
                 if ln.strip().startswith('DNS=')]
    assert dns_lines == ['DNS=8.8.8.8'], content
    domains = [ln.strip() for ln in content.splitlines()
               if ln.strip().startswith('Domains=')]
    assert not domains, content


def test_link_binds_private_zones_to_bind(host):
    # The private namespace must reach the host's own bind ONLY: the connection
    # attached to the default-route device carries the host's own IP in
    # ipv4.dns, route-only (~) company domain and reverse zone in
    # ipv4.dns-search, and ignore-auto-dns. Device and profile are discovered
    # at runtime so the assertion holds on any NIC name/topology.
    with host.sudo():
        dev = host.check_output(
            "ip route show default | awk '{print $5; exit}'").strip()
        assert dev, 'no default route device found'
        conn = host.check_output(
            'nmcli -g GENERAL.CONNECTION device show %s'
            % dev).strip().splitlines()[0]
        assert conn and conn != '--', \
            'no NetworkManager connection on %s' % dev
        # -g (get-values) implies terse; adding -t is a duplicate-option
        # error. Lists come back comma-joined — normalize ';' and ',' to
        # spaces before splitting.
        out = host.check_output(
            'nmcli -g ipv4.dns,ipv4.dns-search,ipv4.ignore-auto-dns '
            'connection show "%s"' % conn)
    lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
    assert len(lines) >= 3, out
    # -t variants prefix lines with "field:"; --get-values ones do not —
    # accept both.
    vals = []
    fields = ('ipv4.dns', 'ipv4.dns-search', 'ipv4.ignore-auto-dns')
    for field, line in zip(fields, lines):
        vals.append(line[len(field) + 1:] if line.startswith(field + ':')
                    else line)
    host_ips = [a.split('/')[0] for a in host.interface(dev).addresses
                if '.' in a]
    assert vals[0].replace(';', ' ').replace(',', ' ').split() == host_ips, \
        (vals, host_ips)
    inv_host = host.ansible.get_variables()["inventory_hostname"]
    domain = inv_host.split(".", 1)[1]
    search = vals[1].replace(';', ' ').replace(',', ' ').split()
    assert f'~{domain}' in search, vals
    reverse = [d for d in search
               if d.startswith('~') and d.endswith('.in-addr.arpa')]
    assert reverse, vals
    assert vals[2] == 'yes', vals


def test_resolved_live_state_scoped(host):
    # Live-daemon counterpart of the profile assertions above: a stale
    # resolved can sit under a correct-looking profile (the trailing-whitespace
    # defect class), so the running state is asserted too — but SCOPED. Bound
    # link: DNS is exactly the host's own bind address (a leaked DHCP
    # resolver, or ignore-auto-dns not applied, shows up here) and its domains
    # are exactly the configured route-only set. Global: carries the public
    # fallback and NO route-only ("~") domain — a drop-in Domains= line would
    # reappear here and re-open the NXDOMAIN hole. NEVER assert an exact
    # global DNS set: the NAT NIC's DHCP resolver legitimately joins the
    # default pool (containment only).
    with host.sudo():
        dev = host.check_output(
            "ip route show default | awk '{print $5; exit}'").strip()
        assert dev, 'no default route device found'
        conn = host.check_output(
            'nmcli -g GENERAL.CONNECTION device show %s'
            % dev).strip().splitlines()[0]
        assert conn and conn != '--', \
            'no NetworkManager connection on %s' % dev
        stored_dns = host.check_output(
            'nmcli -g ipv4.dns connection show "%s"' % conn).strip()
        stored_search = host.check_output(
            'nmcli -g ipv4.dns-search connection show "%s"' % conn).strip()
        dns_out = host.check_output('resolvectl dns')
        domain_out = host.check_output('resolvectl domain')
        status_out = host.check_output('resolvectl status')

    def parse(out):
        # 'resolvectl dns'/'domain': a leading Global: header (servers may
        # wrap on continuation lines), then '<idx> (<dev>): <values…>' per
        # link.
        per_dev, glob, current = {}, [], 'Global'
        for raw in out.splitlines():
            line = raw.strip()
            if not line:
                continue
            # Fedora/systemd renders '<idx> (<dev>): <values>' behind a
            # 'Link ' header ('Link 2 (enp0s5): 10.211.55.161'); older
            # variants write 'Link: 2 …'.
            m = re.match(r'^Link[:]?\s+(\d+)\s*\(([^)]+)\):\s*(.*)$', line)
            if m:
                current = m.group(2)
                per_dev.setdefault(current, [])
                per_dev[current] += m.group(3).replace(
                    ';', ' ').replace(',', ' ').split()
                continue
            if line.startswith('Global'):
                current = 'Global'
                head = line.split(':', 1)[1] if ':' in line else ''
                glob += head.replace(';', ' ').replace(',', ' ').split()
                continue
            target = glob if current == 'Global' else per_dev[current]
            target += line.replace(';', ' ').replace(',', ' ').split()
        return per_dev, glob

    live_dns, global_dns = parse(dns_out)
    live_domains, global_domains = parse(domain_out)

    # Bound link: sole responder for the private namespaces.
    assert dev in live_dns, \
        'bound link %s absent from resolvectl dns:\n%s' % (dev, dns_out)
    expected_dns = set(
        stored_dns.replace(';', ' ').replace(',', ' ').split())
    assert set(live_dns[dev]) == expected_dns, (live_dns[dev], stored_dns)
    expected_domains = set(
        stored_search.replace(';', ' ').replace(',', ' ').split())
    assert expected_domains, \
        'profile carries no route-only domains: %s' % stored_search
    assert set(live_domains.get(dev, [])) == expected_domains, \
        (live_domains.get(dev), expected_domains)
    assert all(d.startswith('~') for d in expected_domains), expected_domains

    # Global pool: fallback present, never a route-only domain.
    assert '8.8.8.8' in global_dns, \
        ('public fallback missing from global DNS', dns_out)
    route_only_global = [d for d in global_domains if d.startswith('~')]
    assert not route_only_global, \
        ('route-only domain leaked into the global pool', domain_out)
    # The global [Resolve] section must also not list the bind address
    # unscoped.
    host_ips = [a.split('/')[0] for a in host.interface(dev).addresses
                if '.' in a]
    global_status = status_out.split('Link')[0]
    leaked = [ip for ip in host_ips if ip in global_status]
    assert not leaked, \
        ('bind address present in the resolved global section', global_status)
