# gehört on Oracle Cloud Always Free

1. Oracle console: create a VM. Image Ubuntu 24.04, shape VM.Standard.A1.Flex, 2 OCPU / 12 GB
   (the Always Free limit). Download the SSH key it offers. Note the public IP.
2. Oracle console: VCN, then Security List, then add Ingress rules: TCP 80 and TCP 443 from 0.0.0.0/0.
3. `ssh -i <key> ubuntu@<IP>`, then:
   `curl -fsSLO https://raw.githubusercontent.com/ColdZero00/pflegegeld-assistant/main/deploy/oracle/setup.sh && bash setup.sh https://github.com/ColdZero00/pflegegeld-assistant.git`
   (private repo: use `https://<github-user>:<read-only token>@github.com/ColdZero00/pflegegeld-assistant.git`)
4. `nano /opt/gehoert/.env`: paste OPENAI_API_KEY and ELEVENLABS_API_KEY, then `sudo systemctl restart gehoert`.
5. Open the demo link the script printed. Logs: `journalctl -u gehoert -f`. Update: `bash /opt/gehoert/deploy/oracle/update.sh`.
