# Security

## Firewall

UFW is configured to deny all incoming traffic by default and allow all outgoing. SSH is rate-limited. [Mosh](https://mosh.org/) (UDP) is allowed. Outbound SMTP (port 25) is blocked to prevent abuse if the host is compromised — most providers enforce this at the network layer too, but it's cheap insurance.

## SSH

Root login, password authentication, and empty passwords are all disabled. Only the configured user is allowed (`AllowUsers`). `MaxAuthTries` is set to 3. Idle sessions time out after 10 minutes of inactivity.

## fail2ban

Monitors SSH login attempts. After 3 failures within 10 minutes the source IP is banned for 1 hour. Logs to the systemd journal.

## Sudo

The user account has `NOPASSWD: ALL` sudo access. The account has no password, so there is nothing to brute-force. Sudo restrictions are a defense against an attacker who already has a shell — that's out of scope for a single-user VPS.

## Unattended upgrades

Security updates are applied automatically. A commented reboot block (3am, kernel updates only) is included in the config — uncomment it to enable automatic reboots, or delete it to reboot manually.

## First boot

Runs `package_update` and `package_upgrade`, reboots if a freshly installed package (e.g. a kernel update) requires it, and sets up auto-sized swap (up to 4GB).
