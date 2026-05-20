# RADIUS MAC Management System

<p align="center">
  <img src="screenshot.png" alt="RADIUS MAC Management Screenshot" width="700">
</p>

Manage MAC addresses for SSID access control via FreeRADIUS (MAB).  
Each device can be assigned to specific SSIDs.

## Quick Start

```bash
# 1. Set environment variables
cp .env.example .env
# Edit .env: AUTH_USERNAME, AUTH_PASSWORD, DB_PASSWORD
# Set RADIUS Shared Secret in raddb/clients.conf

# 2. Build and start
docker compose build
docker compose up -d

# 3. Open frontend
# http://<server-ip>:8080
```

**Default web frontend credentials:** `admin` / `changeme` – change in `.env` before use!

---

## Applying Updates

```bash
git pull
docker compose build --no-cache app   # Rebuild app container
docker compose up -d app
```

Rebuild FreeRADIUS or MariaDB (only when `raddb/` or schema changes):

```bash
docker compose build --no-cache
docker compose up -d
```

---

## Configuration

### RADIUS Shared Secret

File `raddb/clients.conf` – `secret` must match the UniFi Controller:

```
client ubiquiti {
    ipaddr      = 192.168.1.0/24   # AP subnet
    secret      = radius_secret_change_me
    nas_type    = other
    require_message_authenticator = true
}
```

After change: `docker compose build freeradius && docker compose up -d freeradius`

### SSID Networks

Configured SSIDs are managed in the web frontend:  
**Header → "SSIDs"** – add, rename, and delete SSIDs there.

SSIDs are managed exclusively through the web frontend. When renaming, all
existing MAC assignments are automatically updated.

### Ubiquiti UniFi Controller

**Settings → Profiles → RADIUS → Create new:**

| Field | Value |
|---|---|
| RADIUS IP | IP of the Docker host |
| Auth Port | 1812 |
| Shared Secret | (as set in `clients.conf`) |
| Auth Type | PAP |

Use **one** profile for all SSIDs. In each SSID, enable
**MAC-based Authentication** and disable the built-in MAC filter –
FreeRADIUS handles access control completely. FreeRADIUS distinguishes
networks via the `Called-Station-Id` which the AP sends automatically.

---

## External Database

To use an existing MariaDB instance, omit the bundled container:

```bash
# Add to .env
DB_HOST=192.168.1.50
DB_PORT=3306

# Start without MariaDB container
docker compose -f docker-compose-without-mariadb.yml up -d
```

The schema must be imported manually once:

```bash
mariadb -h 192.168.1.50 -u radius -p radius < db/init/01-schema.sql
```

---

## Ports

| Port | Protocol | Purpose |
|---|---|---|
| `8080/tcp` | HTTP | Web frontend & API |
| `1812/udp` | UDP | RADIUS Authentication |
| `1813/udp` | UDP | RADIUS Accounting |

---

## Testing RADIUS

```bash
# Without SSID check (radtest, for quick checks)
docker compose exec freeradius radtest <mac> <mac> localhost 0 <secret>

# With SSID (like a real AP)
echo "User-Name=<mac>,User-Password=<mac>,Called-Station-Id=aa:bb:cc:dd:ee:ff:SSID" | \
  docker compose exec -T freeradius radclient localhost auth <secret>
```

`<mac>` = normalized MAC without separators, e.g. `aabbccddeeff`  
`<secret>` = value from `raddb/clients.conf`

---

## MAC Format

The backend automatically normalizes all common formats:

- `AA:BB:CC:DD:EE:FF`
- `AA-BB-CC-DD-EE-FF`
- `aabbccddeeff`

Internal storage and FreeRADIUS usage: lowercase, no separators.

---

## Import

### Bulk Import (Text)

One MAC per line, optionally followed by a label:

```
AA:BB:CC:DD:EE:FF
AA-BB-CC-DD-EE-FF Printer Floor 2
aabbccddeeff Laptop John Doe
```

In the dialog, select the target SSIDs. If a MAC already exists,
the selected SSIDs are **added** (no duplicates, no error).

### CSV Import

Format (first row = header):

```csv
MAC,Label,Device Type,Comment
AA:BB:CC:DD:EE:FF,Printer Floor 2,Printer,HP LaserJet
```

`Device Type` and `Comment` are optional. Imported MACs receive access to
all configured SSIDs. Existing MACs are supplemented with missing SSIDs.

---

## Backup

Persistent state is stored in the Docker volume `mariadb-data`. Backup:

```bash
docker compose exec mariadb sh -c \
  'mariadb-dump -u"$MARIADB_USER" -p"$MARIADB_PASSWORD" "$MARIADB_DATABASE"' > backup.sql
```

Restore:

```bash
docker compose exec -T mariadb sh -c \
  'mariadb -u"$MARIADB_USER" -p"$MARIADB_PASSWORD" "$MARIADB_DATABASE"' < backup.sql
```

---

## Logs

```bash
docker compose logs -f freeradius   # RADIUS requests
docker compose logs -f app          # API access
docker compose logs -f mariadb      # Database
```

Watch Accept/Reject decisions live:

```bash
docker compose logs -f freeradius | grep "Auth:"
```

---

## API Documentation

Interactive Swagger docs: `http://<server-ip>:8080/docs`
