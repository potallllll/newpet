#!/usr/bin/env bash
# Disposable Linux container fixture only. All inputs are pinned synthetic test components.
set -euo pipefail
test -e /.dockerenv && test "$(hostname)" = np-media-it
test "$(id -u)" = 0
umask 077
echo '3bbb8ac72e9f9238d51ec6d52d8c34ab78967061ce6d15908fcbe4c4fb2bea3a  /input/vendor.deb' | sha256sum -c - >/dev/null
install -d -m 0755 /srv/np /srv/np/vendor
dpkg-deb -x /input/vendor.deb /srv/np/vendor
v=/srv/np/vendor/usr/local
export LD_LIBRARY_PATH="$v/lib"
test "$("$v/bin/clamscan" --version | cut -d/ -f1)" = 'ClamAV 1.4.7'
cd /db
sha256sum -c <<'LOCK' >/dev/null
0b2182d229f46981ec8f535382222f7c9dfdd656b250ad47988b910a8d302365  main.cvd
26c87812416795d73f26f2c2b1ad4eaf4aba8c393de31ac489c30f254e43d6a6  daily.cvd
6d4aa01f219e988060fc419f495d07f27e0cdf1a2cccc065971da922c76f7ffb  bytecode.cvd
LOCK
test "$(ls -A1 | sort | xargs)" = 'bytecode.cvd daily.cvd main.cvd'
install -d -m0755 /srv/np/db
install -m0444 -o root -g root /db/{main,daily,bytecode}.cvd /srv/np/db/
cd /srv/np/db
for f in main.cvd daily.cvd bytecode.cvd; do "$v/bin/sigtool" --info "$f" | grep -q 'Verification OK'; done
groupadd --system npipc; useradd --system -U -M -G npipc npav; useradd --system -U -M -G npipc npapi
install -d -m 0750 -o npav -g npipc /run/npav
install -d -m 0700 -o npapi -g npapi /var/lib/npmedia
cat >/srv/np/clamd.conf <<'CONF'
Foreground yes
DatabaseDirectory /srv/np/db
OfficialDatabaseOnly yes
FailIfCvdOlderThan 3
LocalSocket /run/npav/clamd.sock
LocalSocketGroup npipc
LocalSocketMode 660
FixStaleSocket yes
MaxThreads 1
MaxQueue 2
MaxConnectionQueueLength 2
StreamMaxLength 10M
MaxScanSize 32M
MaxFileSize 12M
MaxScanTime 8000
ReadTimeout 12
CommandReadTimeout 5
SendBufTimeout 2000
SelfCheck 0
ConcurrentDatabaseReload no
ExitOnOOM yes
DisableCache yes
HeuristicAlerts yes
AlertBrokenMedia yes
AlertExceedsMax yes
BytecodeSecurity TrustSigned
LogSyslog no
CONF
install -m0444 -o root -g root /input/runtime-lock.json /srv/np/runtime-lock.json
h(){ sha256sum "$1" | cut -d' ' -f1; }
cat >/srv/np/generation.json <<GEN
{"schema":"newpet-clamd-1","runtime_lock_file":"/srv/np/runtime-lock.json","runtime_lock_sha256":"$(h /srv/np/runtime-lock.json)","engine":"1.4.7","daily_serial":"28227","daily_built_at":"2026-12-31T06:28:21Z","version_reply":"ClamAV 1.4.7/28227/Thu Dec 31 06:28:21 2026","socket":"/run/npav/clamd.sock","peer_user":"npav","socket_group":"npipc","clamd_sha256":"$(h "$v/sbin/clamd")","libclamav_sha256":"$(h "$v/lib/libclamav.so.12")","config_sha256":"$(h /srv/np/clamd.conf)","main_sha256":"$(h main.cvd)","daily_sha256":"$(h daily.cvd)","bytecode_sha256":"$(h bytecode.cvd)"}
GEN
chmod 0444 /srv/np/{generation.json,clamd.conf}
echo "IT_VERIFIED_CVD_MANIFEST=$(h /srv/np/generation.json)"
