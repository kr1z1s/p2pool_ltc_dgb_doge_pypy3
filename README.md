# p2pool LTC / DGB scrypt / DOGE (Python 3 / PyPy 3)

Python 3 port of the P2Pool V36/3601 share-chain engine for **Litecoin (LTC)** and **DigiByte scrypt (DGB)** with public **Dogecoin (DOGE)** merged mining through the bundled `mm-adapter` service.

Litecoin and DigiByte scrypt share the same V36 engine and almost the same source tree; the active network is selected with `--net`:

| Pool | `--net` | Sharechain P2P | Stratum | Web dashboard | DOGE RPC adapter |
|---|---|---:|---:|---:|---:|
| Litecoin | `litecoin_v36` | 9326 | 9327 | 9328 | `mm-adapter` on 44556 |
| DigiByte scrypt | `digibyte_scr_v36` | 5024 | 5025 | 5026/configured | `mm-adapter` on 44557 |

This repository is the cleaned initial revision of our shared LTC/DGB-scrypt engine. Runtime data (`data/`), daemon wallets, credentials and node-specific configs are not included.

## How DOGE merged mining works

The pool talks to the bundled `mm-adapter` (in `mm-adapter/`) over JSON-RPC. The adapter, in turn, talks to a synced `dogecoind` daemon and provides merged-mining templates for the V36 share format. This is public, miner-visible merged mining:

- DOGE payouts are included in V36 share data for miners who provide a DOGE payout address.
- `--merged-operator-address` sets the DOGE address used for the operator-fee portion of shares (optional; set it to your own Dogecoin address).
- For a miner username, append a comma and a Dogecoin address to the parent-coin address:

```text
LTC_ADDRESS,DOGE_ADDRESS
DGB_ADDRESS,DOGE_ADDRESS
```

The separator can be `,`, `|` or `;`; an optional `.workername` suffix follows the DOGE address (`LTC_ADDRESS,DOGE_ADDRESS.rig1`). Miner payouts are paid to the parent address and the attached DOGE address.

## Requirements

- Linux x86_64.
- **Python 3.10+**, with **PyPy 3.10** recommended for the pool engine (tested: PyPy 3.10.16, Twisted 26.10.0).
- **Python 3.10+ on CPython** for `mm-adapter` (it uses asyncio; PyPy is not required for the adapter).
- Fully synced daemons:
  - Litecoin Core (`litecoind`) for LTC;
  - DigiByte Core (`digibyted`) v9.26.x for DGB scrypt;
  - Dogecoin Core (`dogecoind`) for DOGE.
- RPC credentials in each daemon config; do not expose daemon RPC ports publicly.

### Install pool dependencies

```bash
sudo apt-get update
sudo apt-get install -y gcc make git libssl-dev pkg-config python3 python3-venv python3-pip
# Install PyPy 3.10 (or use pypy3 >= Python 3.10)
pypy3 -m ensurepip
pypy3 -m pip install --upgrade pip
pypy3 -m pip install -r requirements.txt
pypy3 -m compileall -q p2pool
```

The vendored `SOAPpy`, `wstools` and `nattraverso` directories are used directly from the tree.

## Daemon configuration

### Litecoin Core

`~/.litecoin/litecoin.conf`:

```ini
server=1
rpcuser=poolrpc
rpcpassword=change-this-to-a-long-random-password
rpcbind=127.0.0.1
rpcallowip=127.0.0.1
rpcport=9332
port=9333
```

### DigiByte Core

`~/.digibyte/digibyte.conf`:

```ini
server=1
rpcuser=poolrpc
rpcpassword=change-this-to-a-long-random-password
rpcbind=127.0.0.1
rpcallowip=127.0.0.1
# DigiByte Core mainnet defaults: RPC 14022, P2P 12024
```

### Dogecoin Core

`~/.dogecoin/dogecoin.conf`:

```ini
server=1
rpcuser=dogerpc
rpcpassword=change-this-to-a-long-random-password
rpcbind=127.0.0.1
rpcallowip=127.0.0.1
rpcport=22555
port=22556
```

Start all daemons and verify sync with their respective `*-cli getblockchaininfo` commands.

## Setting up the mm-adapter

```bash
cd mm-adapter
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
cp config.example.yaml config.yaml
# edit config.yaml:
#   server.host / server.port (44556 for LTC, 44557 for DGB)
#   server.rpc_user / server.rpc_password (match --merged URL credentials)
#   upstream.host 127.0.0.1, upstream.port 22555
#   upstream.rpc_user / upstream.rpc_password (match dogecoin.conf)
#   chain.chain_id 98
python3 adapter.py --config config.yaml
```

`run-mm-adapter.sh` is a convenience wrapper:

```bash
./run-mm-adapter.sh config.yaml
```

You can run two adapter instances for LTC and DGB, each with its own config and port, or use one adapter port if both pools point to the same DOGE daemon. For a systemd deployment, create a unit that starts `python3 /opt/.../mm-adapter/adapter.py --config /opt/.../mm-adapter/config.yaml` and restarts on failure. `mm-adapter/Dockerfile` and the example configs are included for container/development use.

> The adapter's `server.rpc_user` / `server.rpc_password` are what you pass in the pool's `--merged http://USER:PASSWORD@127.0.0.1:PORT/` URL. The `upstream` credentials are the Dogecoin daemon's RPC credentials. Keep `config.yaml` mode `600`.

## Running Litecoin pool

```bash
pypy3 run_p2pool.py \
  --net litecoin_v36 \
  -a LYourLitecoinPayoutAddress \
  --merged http://mmuser:change-me@127.0.0.1:44556/ \
  --merged-operator-address DYourDogecoinOperatorAddress \
  --fee 1 --give-author 0 --no-bugreport --disable-upnp \
  --datadir /var/lib/p2pool-ltc3 \
  --bitcoind-config-path /home/pool/.litecoin/litecoin.conf \
  --p2pool-port 9326 --worker-port 0.0.0.0:9327 --web-port 9328
```

- Stratum: `stratum+tcp://YOUR_HOST:9327`
- c2pool web dashboard/API: `http://YOUR_HOST:9328/static/dashboard.html` (JSON also `/local_stats`, `/global_stats`, `/peer_list`, `/merged_stats`, `/miner_payouts`).
- Miner username: `LYourLitecoinPayoutAddress` receives both LTC and DOGE payouts on the same key, or `LYourLitecoinPayoutAddress,DYourDogecoinPayoutAddress` for separate LTC and DOGE payout addresses. Optional worker suffix: `... .rig1`. Do not use an `M…` Litecoin address without an explicit DOGE address: `M…` is a P2SH/segwit script that Dogecoin Core cannot spend; use `L…`/`ltc1q…` or specify `LTC_ADDRESS,DOGE_ADDRESS`.

## Running DigiByte scrypt pool

```bash
pypy3 run_p2pool.py \
  --net digibyte_scr_v36 \
  -a DYourDigiBytePayoutAddress \
  --merged http://mmuser:change-me@127.0.0.1:44557/ \
  --merged-operator-address DYourDogecoinOperatorAddress \
  --fee 1 --give-author 0 --no-bugreport --disable-upnp \
  --datadir /var/lib/p2pool-dgb-scr3 \
  --bitcoind-config-path /home/pool/.digibyte/digibyte.conf \
  --p2pool-port 5024 --worker-port 0.0.0.0:5025 --web-port 5026
```

- Stratum: `stratum+tcp://YOUR_HOST:5025`
- c2pool web dashboard/API: `http://YOUR_HOST:5026/static/dashboard.html`.
- Miner username: `DYourDigiBytePayoutAddress` receives both DGB and DOGE payouts on the same key, or `DYourDigiBytePayoutAddress,DYourDogecoinPayoutAddress` for separate DGB and DOGE payout addresses. Optional worker suffix: `... .rig1`. Do not use an `S…` DigiByte address without an explicit DOGE address: `S…` is a P2SH/segwit script that Dogecoin Core cannot spend; use `D…` or specify `DGB_ADDRESS,DOGE_ADDRESS`.

Use different `--datadir` and ports for LTC and DGB. Both networks are V36 share chains (`MINIMUM_PROTOCOL_VERSION = 3601`, `P2P_PROTOCOL_VERSION = 3601`).

## Running as a service

Example `systemd` unit for Litecoin (copy and adjust for DGB):

```ini
[Unit]
Description=P2Pool Litecoin + DOGE merged
After=network-online.target
Wants=network-online.target

[Service]
User=p2pool
Group=p2pool
WorkingDirectory=/opt/p2pool-ltc3
ExecStart=/usr/local/bin/pypy3 run_p2pool.py --net litecoin_v36 -a LYourLitecoinPayoutAddress --merged http://mmuser:change-me@127.0.0.1:44556/ --merged-operator-address DYourDogecoinOperatorAddress --fee 1 --give-author 0 --no-bugreport --disable-upnp --datadir /var/lib/p2pool-ltc3 --bitcoind-config-path /home/pool/.litecoin/litecoin.conf --p2pool-port 9326 --worker-port 0.0.0.0:9327 --web-port 9328
Restart=on-failure
RestartSec=10
LimitNOFILE=65536

[Install]
WantedBy=multi-user.target
```

Start the adapter first (or add `After=`/`Wants=` for its unit), then the pool.

## Command-line options

Run `pypy3 run_p2pool.py --help` for the full list. Common options:

- `--net NET` — `litecoin_v36` or `digibyte_scr_v36`.
- `-a, --address ADDRESS` — parent-chain pool payout address.
- `--merged URL` — URL of the `mm-adapter` for public DOGE merged mining: `http://USER:PASSWORD@127.0.0.1:PORT/`.
- `--merged-operator-address ADDRESS` — DOGE payout address for the operator-fee portion of shares.
- `--datadir DIR` — share-chain/log directory.
- `--bitcoind-config-path FILE`, `--bitcoind-address HOST`, `--bitcoind-rpc-port PORT`, `--bitcoind-p2p-port PORT` — daemon connection settings.
- `--p2pool-port PORT`, `-n/--p2pool-node ADDR[:PORT]` — share-chain P2P.
- `--worker-port [ADDR:]PORT`, `--web-port PORT` — Stratum and optional separate web listener.
- `--fee PERCENT`, `--give-author PERCENT`, `--coinbtext TEXT`.
- `--disable-upnp`, `--no-bugreport`, `--debug`, `--logfile FILE`.

## Layout

- `run_p2pool.py` — entry point.
- `p2pool/networks/litecoin_v36.py`, `p2pool/networks/digibyte_scr_v36.py` — LTC and DGB scrypt V36 share-chain profiles.
- `p2pool/ltc_merged.py` — V36/3601 share wire types, exponential-decay PPLNS weights, Dogecoin merged payout/coinbase logic, AuxPoW commitment and verification.
- `p2pool/work.py`, `main.py`, `web.py`, `web_ext.py`, `data.py`, `node.py`, `bitcoin/`, `util/` — pool engine and API.
- `p2pool/test/test_ltc_merged.py` — V36/DOGE merged-mining unit tests.
- `mm-adapter/` — public Dogecoin merged-mining RPC adapter (Python asyncio): `adapter.py`, `test_adapter.py`, example configs, `Dockerfile`, `requirements.txt`, `README.md`.
- `web-static/` — c2pool dashboard interface, including `sharechain-explorer` (the only bundled web interface).
- `conf/`, `dev/`, `SOAPpy/`, `wstools/`, `nattraverso/` — upstream P2Pool support files.

## Tests

```bash
# pool unit tests (some need optional golden fixtures; set P2POOL_GOLDEN_DIR if you have them)
pypy3 -m unittest p2pool.test.test_ltc_merged

# mm-adapter smoke test (requires a running adapter; it is a manual RPC script)
python3 mm-adapter/test_adapter.py http://USER:PASSWORD@127.0.0.1:44556/
```

## Security notes

- Keep daemon RPC and the mm-adapter bound to `127.0.0.1` unless you intentionally run it behind a protected private network.
- Use long random RPC passwords and `chmod 600` on `config.yaml`, `litecoin.conf`, `digibyte.conf`, `dogecoin.conf`.
- Run the pool and adapter as unprivileged users; open only Stratum/p2p ports required by miners/peers.
- Back up daemon wallets separately from p2pool `--datadir`.

## License

The original P2Pool code is distributed under the GNU General Public License v3 (see `COPYING`). Python 3/PyPy port, V36 share format support and the `mm-adapter` additions follow the same license.
## Credits

Original P2Pool was created by **forrestv**. Significant contributions and maintenance were made by **veqtrus**, **Robert LeBlanc** and **jtoomim**. Thanks to **frstrtr** for the P2Pool work and for **c2pool**; the c2pool dashboard/API interface and V36-compatible share formats are used in this repository. Thanks also to all upstream P2Pool, c2pool and miner-software contributors.


## What is different from the original P2Pool pools

Python 3 / PyPy 3 V36/3601 P2Pool engine shared by Litecoin and DigiByte scrypt, with public Dogecoin merged mining through the bundled `mm-adapter`. Main differences from the upstream Python 2 P2Pool/c2pool-compatible trees:

- **Fast block-template parsing and low-latency work generation**: modern `getblocktemplate` responses with transaction dictionaries are consumed directly as raw dicts (no Python transaction unpack/re-serialization on the hot path); transaction-id hashes are cached in `txidcache` (rolling 30-minute cache), and parsed template/transaction maps are cached per work template (`_template_cache` in `work.py`) so repeated miner requests and new work do not rebuild the full transaction map each time (with optional native `fastcrypto` merkle acceleration in the Bitcoin-family trees). Together with low-latency stratum socket handling and fresh-work keepalive, this reduces work-generation latency, stale/DOA shares and orphan blocks.
- **Python 3 / PyPy 3 shared engine**: one tree serves `litecoin_v36` and `digibyte_scr_v36`; both use V36/3601 share versions and protocol 3601.
- **c2pool-compatible V36 share format and merged mining**: V36/3601 share wire types, exponential-decay PPLNS weights, `merged_addresses`/`merged_coinbase_info`/`merged_payout_hash`, canonical Dogecoin merged coinbase and AuxPoW commitment/validation. A miner can attach a DOGE payout address to the parent address in the Stratum username.
- **Bundled `mm-adapter`**: an asyncio Python 3 service that bridges p2pool's `getblocktemplate`/AuxPoW requests to a standard Dogecoin Core daemon and builds multi-address merged coinbases.
- **`--merged-operator-address`**: optional DOGE address for the operator-fee share of merged rewards; configurable per deployment.
- **c2pool-compatible web/API**: c2pool dashboard in `web-static`; c2pool compatibility endpoints (`/api/pools`, `/api/node_topology`, `/sharechain/*`, `/merged_stats`, `/pplns`, `/v36_status`, `/best_share`, `/node_info`), rich currency info, low-height stats fallback and `/recent_blocks` miner field.
- **Stratum/ASIC improvements**: `clean_jobs` on parent work changes only, accepted-only vardiff, idle downshift with floor, lower-only `suggest_difficulty`, keepalive job refresh and integer difficulty formatting.
- **Bootstrap list**: includes our four public nodes (`p2p-spb.xyz`, `ekb.p2p-spb.xyz`, `usa.p2p-spb.xyz`, `rov.p2p-spb.xyz`) plus applicable c2pool seeds (`ltc.voidbind.com`, `dgb.voidbind.com:9435`).
