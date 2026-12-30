#!/bin/sh
# Disposable test container only. Never execute on a PegaProx server.
set -eu
test -f /.dockerenv
test ! -e /var/lib/pegaprox
test ! -e /opt/physical-hosts
apt-get update -qq
apt-get install --no-install-recommends -y python3 openssh-client systemd
useradd --system --user-group pegaprox
install -d -m 755 -o pegaprox -g pegaprox /var/lib/pegaprox/plugins
cd /src
# Container has no PID 1 systemd. Simulate manager calls and validate units separately.
mkdir /tmp/mock
printf '%s\n' '#!/bin/sh' 'case "$1" in is-active) exit 3 ;; daemon-reload|disable) exit 0 ;; *) exit 1 ;; esac' >/tmp/mock/systemctl
chmod 755 /tmp/mock/systemctl
export PATH=/tmp/mock:$PATH
python3 -I manage.py install --apply
systemd-analyze verify /etc/systemd/system/physical-hosts.service /etc/systemd/system/physical-hosts.timer
runuser -u pegaprox -- sh -c 'umask 027; echo "{}" >/var/lib/physical-hosts/ui/settings.json'
runuser -u phmon -- sh -c 'umask 027; python3 -I -B /opt/physical-hosts/poll.py'
runuser -u pegaprox -- test -r /var/lib/physical-hosts/data/history.db
runuser -u phmon -- test ! -w /var/lib/physical-hosts/ui/settings.json
python3 -I manage.py upgrade --apply
mv /var/lib/pegaprox/plugins/.previous-physical-hosts /tmp/first
python3 -I manage.py remove --apply
test -s /var/lib/physical-hosts/data/history.db
test ! -e /var/lib/pegaprox/plugins/physical_hosts
