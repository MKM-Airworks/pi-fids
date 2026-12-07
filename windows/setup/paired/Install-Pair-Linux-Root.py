"""Install the fixed NTP helper and exact sudo rules; do not run the helper."""
from pathlib import Path
import sys,shutil,datetime,subprocess
source=Path(sys.argv[1]);root=Path('/var/lib/pifids-cutover/backups')/('setup-'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S'));root.mkdir(parents=True)
helper=Path('/usr/local/sbin/pifids-cutover-ntp');sudoers=Path('/etc/sudoers.d/pifids-cutover')
for p in [helper,sudoers]:
 if p.exists():shutil.copy2(p,root/p.name)
shutil.copy2(source/'pifids-cutover-ntp',helper);helper.chmod(0o755)
rules='mkmadmin ALL=(root) NOPASSWD: /usr/local/sbin/pifids-cutover-ntp 192.168.0.157, /usr/local/sbin/pifids-cutover-ntp 192.168.0.75\n'
p=source/'sudoers-candidate';p.write_text(rules);subprocess.run(['/usr/sbin/visudo','-cf',str(p)],check=True,stdout=subprocess.DEVNULL);shutil.copy2(p,sudoers);sudoers.chmod(0o440)
print('Fixed two-source helper installed; time source unchanged')
