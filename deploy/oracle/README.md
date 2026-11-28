# gehört on Oracle Cloud Always Free

1. Oracle console: create a VM. Image Ubuntu 24.04, shape VM.Standard.A1.Flex, 2 OCPU / 12 GB
   (the Always Free limit). Download the SSH key it offers. Note the public IP.
2. Oracle console: VCN, then Security List, then add Ingress rules: TCP 80 and TCP 443 from 0.0.0.0/0.
3. The repository is private, so create a GitHub token first: GitHub, Settings, Developer settings,
   Fine-grained token, only this repository, Contents: Read-only. Then `ssh -i <key> ubuntu@<IP>` and run:
   `URL=https://<github-user>:<token>@github.com/ColdZero00/pflegegeld-assistant.git`
   `sudo apt-get update && sudo apt-get install -y git && git clone "$URL" /tmp/gehoert && bash /tmp/gehoert/deploy/oracle/setup.sh "$URL"`
4. `nano /opt/gehoert/.env`: paste OPENAI_API_KEY and ELEVENLABS_API_KEY, then `sudo systemctl restart gehoert`.
5. Open the demo link the script printed. Logs: `journalctl -u gehoert -f`. Update: `bash /opt/gehoert/deploy/oracle/update.sh`.
