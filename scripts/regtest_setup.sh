#!/usr/bin/env bash
# Creates a miner wallet and a funded customer wallet on the regtest node.
# Usage: ./scripts/regtest_setup.sh alice 1.0
set -euo pipefail
CUSTOMER="${1:-alice}"; AMOUNT="${2:-1.0}"
source .env
cli() { docker compose exec -T bitcoind bitcoin-cli -regtest -rpcuser="$BITCOIN_RPC_USER" -rpcpassword="$BITCOIN_RPC_PASSWORD" "$@"; }

cli -rpcwallet=miner getwalletinfo >/dev/null 2>&1 || cli createwallet miner >/dev/null
MINER_ADDR=$(cli -rpcwallet=miner getnewaddress)
cli generatetoaddress 101 "$MINER_ADDR" >/dev/null           # mature coinbase

cli createwallet "customer_${CUSTOMER}" >/dev/null 2>&1 || true
CUST_ADDR=$(cli -rpcwallet="customer_${CUSTOMER}" getnewaddress)
cli -rpcwallet=miner sendtoaddress "$CUST_ADDR" "$AMOUNT" >/dev/null
cli generatetoaddress 1 "$MINER_ADDR" >/dev/null
MERCHANT_ADDR=$(cli -rpcwallet=miner getnewaddress)
echo "customer_${CUSTOMER} funded with ${AMOUNT} BTC"
echo "merchant payout address (use when registering the merchant): ${MERCHANT_ADDR}"
echo "to confirm a payment later:  docker compose exec bitcoind bitcoin-cli -regtest -rpcuser=... -rpcpassword=... generatetoaddress 1 ${MINER_ADDR}"
