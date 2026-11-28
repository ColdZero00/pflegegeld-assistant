#!/usr/bin/env bash
# Paste into Oracle Cloud Shell. Creates network + free ARM server (2 OCPU / 12 GB, Ubuntu 24.04),
# opens ports 22/80/443 and starts deploy/oracle/setup.sh on it. Needs URL= (repo URL with read-only token).
set -euo pipefail
: "${URL:?Set URL=https://<github-user>:<token>@github.com/ColdZero00/pflegegeld-assistant.git first}"
C="$OCI_TENANCY"
q() { "$@" --query data.id --raw-output; }
VCN=$(oci network vcn list -c "$C" --display-name gehoert-vcn --query 'data[0].id' --raw-output 2>/dev/null || true)
if [ -z "$VCN" ] || [ "$VCN" = "null" ]; then
  VCN=$(q oci network vcn create -c "$C" --cidr-blocks '["10.0.0.0/16"]' --display-name gehoert-vcn --dns-label gehoert --wait-for-state AVAILABLE)
  IGW=$(q oci network internet-gateway create -c "$C" --vcn-id "$VCN" --is-enabled true --display-name gehoert-igw --wait-for-state AVAILABLE)
  RT=$(oci network vcn get --vcn-id "$VCN" --query 'data."default-route-table-id"' --raw-output)
  oci network route-table update --rt-id "$RT" --force --route-rules \
    "[{\"destination\":\"0.0.0.0/0\",\"destinationType\":\"CIDR_BLOCK\",\"networkEntityId\":\"$IGW\"}]" >/dev/null
  SL=$(oci network vcn get --vcn-id "$VCN" --query 'data."default-security-list-id"' --raw-output)
  rule() { echo "{\"source\":\"0.0.0.0/0\",\"protocol\":\"6\",\"tcpOptions\":{\"destinationPortRange\":{\"min\":$1,\"max\":$1}}}"; }
  oci network security-list update --security-list-id "$SL" --force \
    --ingress-security-rules "[$(rule 22),$(rule 80),$(rule 443)]" \
    --egress-security-rules '[{"destination":"0.0.0.0/0","protocol":"all"}]' >/dev/null
  q oci network subnet create -c "$C" --vcn-id "$VCN" --cidr-block 10.0.0.0/24 --display-name gehoert-subnet --dns-label web --wait-for-state AVAILABLE >/dev/null
fi
SUB=$(oci network subnet list -c "$C" --vcn-id "$VCN" --query 'data[0].id' --raw-output)
IMG=$(oci compute image list -c "$C" --operating-system "Canonical Ubuntu" --operating-system-version "24.04" \
      --shape VM.Standard.A1.Flex --sort-by TIMECREATED --query 'data[0].id' --raw-output)
[ -f ~/.ssh/id_rsa ] || ssh-keygen -q -t rsa -b 4096 -N "" -f ~/.ssh/id_rsa
INST=$(oci compute instance list -c "$C" --display-name gehoert --lifecycle-state RUNNING --query 'data[0].id' --raw-output 2>/dev/null || true)
if [ -z "$INST" ] || [ "$INST" = "null" ]; then
  for AD in $(oci iam availability-domain list -c "$C" --query 'data[].name' --raw-output | tr -d '[]",'); do
    echo "Trying $AD ..."
    INST=$(q oci compute instance launch -c "$C" --availability-domain "$AD" --shape VM.Standard.A1.Flex \
      --shape-config '{"ocpus":2,"memoryInGBs":12}' --image-id "$IMG" --subnet-id "$SUB" --assign-public-ip true \
      --display-name gehoert --ssh-authorized-keys-file ~/.ssh/id_rsa.pub --wait-for-state RUNNING 2>/dev/null) && break || INST=""
  done
fi
[ -n "$INST" ] || { echo "Out of ARM capacity in all zones right now. Wait a few minutes and paste again."; exit 1; }
IP=$(oci compute instance list-vnics --instance-id "$INST" --query 'data[0]."public-ip"' --raw-output)
echo "Server running at $IP. Waiting for SSH ..."
until ssh -o StrictHostKeyChecking=accept-new -o ConnectTimeout=5 ubuntu@"$IP" true 2>/dev/null; do sleep 5; done
ssh ubuntu@"$IP" "sudo apt-get update -qq && sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq git tmux >/dev/null &&
  ([ -d /tmp/gehoert ] || git clone -q '$URL' /tmp/gehoert) &&
  tmux new -d -s setup \"bash /tmp/gehoert/deploy/oracle/setup.sh '$URL' 2>&1 | tee ~/setup.log\""
echo "Install started on the server (15-20 min). Follow it:  ssh ubuntu@$IP tail -f setup.log"
echo "$IP" > ~/gehoert-ip
