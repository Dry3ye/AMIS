# Experimental XM MT5 demo monitor

This is an **optional, read-only prototype**, not a trading system. A private
container installs a user-supplied XM MetaTrader 5 terminal into a fresh Wine
prefix, starts it under Xvfb, and exposes a single bearer-token-protected
snapshot endpoint. The ATOS backend proxies that endpoint over loopback; the
browser uses only the normal relative ATOS API. The **MT5 Demo** dashboard shows
connection state, configured prices, and up to 100 open positions. There is no
order endpoint or order execution in this prototype; the existing execution
adapter is still a rejection stub.

> **Validation boundary:** the gateway and UI have been tested with simulated
> MT5 objects. A successful image build or Wine import test is not an XM login.
> The actual XM installer, initial authorization, Wine/MT5 compatibility,
> broker connection, and read-only controls must be validated on a suitable
> Docker host. If they do not work, stop and investigate; do not relax the
> safety checks or use a trading password to make the prototype connect.

## Mandatory safety boundaries

- Use a **dedicated XM demo account and its investor/read-only password**.
  Never use a real account, contest account, master/trading password, or your
  personal MT5 profile. The terminal attempts to authenticate using what you
  provide *before* the gateway can inspect the account, so the gateway cannot
  prevent an operator from entering the wrong credentials.
- MT5 must report `ACCOUNT_TRADE_MODE_DEMO`, the configured login and exact
  server, a connected terminal, account trading disabled, terminal automated
  trading disabled, external Python trading disabled, and DLL imports disabled.
  These checks are repeated after collection. Real, contest, unknown, changed,
  disconnected, or otherwise unverified states release no account data.
  Double-checking reduces, but cannot eliminate, state-change races.
- `account_info().trade_allowed == False` **does not prove** that the password
  is an investor password; other account restrictions can produce the same
  value. The operator must obtain and use an investor password independently.
  The package installed in the container contains trading capabilities even
  though this gateway calls no order API; anyone with Docker/host access can
  alter the container. The investor credential is an essential boundary.
- A fresh isolated terminal is configured with `[Experts] Enabled=0`,
  `AllowLiveTrading=0`, and `AllowDllImport=0`; its status flags are also
  checked. This configuration and its effectiveness for your exact terminal
  build are **not yet verified on a real host**. MT5's Python `initialize()` can
  launch a terminal if the original process disappears; a supervisor stops on a
  missing terminal but cannot rule out every race. Do not reuse a terminal or
  mount a pre-existing Wine prefix, profiles, experts, scripts, or DLLs.
- Gateway publication is restricted to `127.0.0.1` and protected by a random
  token. **ATOS itself has no user authentication:** its API and UI must also
  stay on loopback unless protected by a separately designed access layer.
  Loopback does not protect against malicious local users, malware, browser
  attacks, Docker administrators, or a compromised host. The gateway listens
  on the container network, where other attached containers can also reach it;
  keep that network trusted. Do not expose either service to the internet or
  publish the gateway on all host interfaces.
- The token and password files are **plaintext on the host**. Compose
  file-backed secrets are not a vault, and Compose's `uid`/`gid`/`mode`
  settings do not change their host-file permissions. Use a private OS account,
  encrypted storage where appropriate, no backup/commit of secrets, and rotate
  credentials if the host is compromised. Never paste credentials into chat,
  issues, logs, shell history, `.env`, or the browser.

## Requirements

This prototype targets a **Linux x86-64 host** (kernel 5.11 or later, with
Syscall User Dispatch and a container security profile permitting `prctl`),
Docker Engine 28 or later, the Compose plugin, enough free disk space for Wine
and the terminal, network access to the broker and dependency sources, Python
3.11/3.12 and Node.js for ATOS, and an XM demo account with an investor password.
Docker Engine 29.4.2 has a [default-seccomp regression](https://github.com/moby/moby/issues/52501)
that blocks Wine's 32-bit `socketcall`; use a patched release (29.4.3 or later
in that series) or another compatible Engine version. Do **not** disable seccomp to work around it.
Older Docker Engine versions have had cases where localhost-published ports
were reachable from the local network; verify your host firewall and port binding
as well. The image is
not expected to be small. Other host architectures, Docker Desktop,
rootless/user-namespace configurations, and different MT5/Wine versions need
separate validation.

Obtain the **official XM MT5 Windows installer** for your XM entity directly
from XM, verify its provenance, and save it outside this repository. The image
does not bundle a broker installer. The installer may download or update
terminal components and may require interactive consent or configuration that
the headless `/auto` mode cannot complete. Check XM's licensing and terms.
The image pins the Windows Python archive, two Python wheels and the WineHQ
repository key by SHA-256, and requests WineHQ **development** version 11.19.
The development build is experimental, Debian packages and the
user-supplied/auto-updating terminal are not fully pinned, and a future MT5
update can break compatibility. Mono/Gecko downloads are disabled to avoid
unattended setup dialogs; if the installer requires them, the prototype may not
work. This version choice addresses [community-reported Wine 10 and recent MT5
compatibility issues](https://github.com/swing-traders/mt5-connector/pull/23),
not a guarantee for XM. The Python archive hash was taken from the official
distribution's published Sigstore bundle; signature verification is not
automated here.

## Setup (Linux Bash, on your own machine)

Run from the repository root. Turn off shell tracing (`set +x`) and avoid
recording the terminal session. The prompts keep values out of command history;
the password prompt does not echo. Enter the **exact server name or address
provided for the demo account**—a server name containing or omitting `demo` is
not proof of account type. The current INI writer supports printable ASCII
server names and printable, non-space ASCII investor passwords.

```bash
set +x
umask 077
export ATOS_MT5_SECRET_DIR="$HOME/.config/atos/mt5-demo"
install -d -m 700 "$ATOS_MT5_SECRET_DIR"

read -r -p 'XM demo login number: ' value
printf '%s\n' "$value" > "$ATOS_MT5_SECRET_DIR/demo_login"
read -r -p 'Exact XM demo server: ' value
printf '%s\n' "$value" > "$ATOS_MT5_SECRET_DIR/demo_server"
read -r -s -p 'XM demo investor password: ' value; printf '\n'
printf '%s\n' "$value" > "$ATOS_MT5_SECRET_DIR/investor_password"
unset value
openssl rand -hex 32 > "$ATOS_MT5_SECRET_DIR/gateway_token"
chmod 600 "$ATOS_MT5_SECRET_DIR"/{demo_login,demo_server,investor_password,gateway_token}

# Use the actual absolute path of the installer obtained directly from XM.
export ATOS_MT5_INSTALLER="$HOME/Downloads/XM-MT5-setup.exe"
# Optional, at most 12 exact XM symbols (broker-specific suffixes may differ).
export ATOS_MT5_SYMBOLS='EURUSD,GBPUSD,USDJPY,XAUUSD'

docker compose -f docker/mt5-demo/compose.yaml up --build -d
```

The Compose service copies the four file-backed secrets into a private container
`tmpfs` as root, then drops to an unprivileged `atos` user before running Wine.
On rootful Docker, the daemon/root staging step needs access to your mode-0600
files. On rootless Docker, the invoking user must own and be able to read them;
user-namespace remapping or Docker Desktop file sharing can impose different
mapping rules. If staging fails, correct the host mapping or use a suitable
secret manager; **do not make the files world-readable**. The image's entrypoint
refuses to stage secrets without the designated tmpfs.

The installer and first Wine prefix initialization may take several minutes.
The prefix is container-private and recreated on each start. The generated
terminal configuration and staging copies are in tmpfs, with `KeepPrivate=0`,
but the terminal or Wine may still write sensitive material to its private
writable layer or logs. Treat that layer as sensitive; `docker compose down`
removes the container, but does not guarantee secure erasure. Do not bind-mount
its home directory or Wine prefix to the host.

Build the UI and start the ATOS backend on the same host, separately from the
container (substitute your own data directory as needed):

```bash
make install                               # once, if not already installed
(cd frontend && npm run build)             # backend serves the built UI
export ATOS_MT5_DEMO_GATEWAY_URL="http://127.0.0.1:${ATOS_MT5_PORT:-8766}"
export ATOS_MT5_DEMO_GATEWAY_TOKEN_FILE="$ATOS_MT5_SECRET_DIR/gateway_token"
cd backend
../.venv/bin/uvicorn atos.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

Open `http://127.0.0.1:8000/mt5-demo` **on that host**. The backend reads the
token file and attaches it server-side; the token is not sent to the browser.
The gateway URL accepts only a literal `http://127.0.0.1` origin. The browser
shows no sample broker data when the prototype is not configured or cannot
verify the account. Refresh manually; snapshots and last ticks may be delayed,
particularly with a closed market. Open position P&L and account balances are
reported in the demo account's currency. If quotes are missing, check the exact
broker symbols and market availability; no price is fabricated.

To inspect generic startup messages or remove the container:

```bash
docker compose -f docker/mt5-demo/compose.yaml logs --tail=30 mt5-demo
docker compose -f docker/mt5-demo/compose.yaml down
```

Run those commands from the repository root, with `ATOS_MT5_SECRET_DIR` and
`ATOS_MT5_INSTALLER` still exported. Do not share unsanitized third-party logs;
Docker, MT5, Wine, your shell, and the host may have their own logging behavior.
Host secret files remain after `down`; remove or rotate them yourself when no
longer needed. Restart ATOS after changing its environment settings. To change
symbols or port, update `ATOS_MT5_SYMBOLS` or `ATOS_MT5_PORT`, recreate the
container, and update the backend URL's port to match.

## Troubleshooting without weakening the checks

- **Not configured:** both `ATOS_MT5_DEMO_GATEWAY_URL` and
  `ATOS_MT5_DEMO_GATEWAY_TOKEN_FILE` must be set when ATOS starts.
- **Gateway unavailable:** the image may still be building, the installer may
  not finish unattended, the terminal may not start under this Wine build, or
  the container may have exited. Check Docker status and generic logs locally.
  Wine initialization can also fail under Docker 29.4.2 or a restrictive nested
  container/seccomp profile; use a compatible engine and review that environment
  instead of running the container with seccomp disabled.
- **Token rejected:** backend and container must use the same 64-character
  lowercase hex token file; recreate the container after rotating it.
- **Account/server mismatch or account not demo:** verify the login, exact
  server and account type with XM. Never try a live account as a workaround.
- **Trading/API/DLL permission check blocked:** the relevant terminal flag is
  on or unavailable. No snapshot is released. A new XM build may have different
  defaults or configuration behavior; this headless prototype does not offer a
  GUI to change them, and its current checks must not be bypassed.
- **Positions unavailable or limit exceeded:** no partial snapshot is shown;
  the bridge limits output to 100 positions and 12 configured symbols.

## Verification performed by developers

`make check` exercises the gateway and public API with injected **fake** MT5
objects, including account switches, real/contest/unknown modes, unsafe flags,
missing data, authentication, bounds, and no-order routes. Frontend tests use
simulated responses. CI also attempts a Docker image build, imports the Windows
dependencies under Wine, and tests secret staging with dummy files; none of
those tests install XM's terminal or contact a broker. See the actual CI result
for the current revision rather than assuming those steps passed.
