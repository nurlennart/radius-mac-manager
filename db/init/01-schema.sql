-- FreeRADIUS check items
CREATE TABLE IF NOT EXISTS radcheck (
    id        INT UNSIGNED NOT NULL AUTO_INCREMENT,
    username  VARCHAR(64)  NOT NULL DEFAULT '',
    attribute VARCHAR(64)  NOT NULL DEFAULT '',
    op        CHAR(2)      NOT NULL DEFAULT '==',
    value     VARCHAR(253) NOT NULL DEFAULT '',
    PRIMARY KEY (id),
    KEY username (username(32))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Configured SSIDs
CREATE TABLE IF NOT EXISTS ssids (
    name        VARCHAR(64)  NOT NULL,
    description VARCHAR(128),
    PRIMARY KEY (name)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Add SSIDs via the web interface (Header → "SSIDs") before first use.

-- MAC ↔ SSID assignment (many-to-many)
CREATE TABLE IF NOT EXISTS mac_ssid (
    mac  VARCHAR(12) NOT NULL,
    ssid VARCHAR(64) NOT NULL,
    PRIMARY KEY (mac, ssid)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Application metadata
CREATE TABLE IF NOT EXISTS mac_metadata (
    mac         VARCHAR(12)  NOT NULL,
    label       VARCHAR(128),
    device_type VARCHAR(64),
    added_by    VARCHAR(64),
    added_at    TIMESTAMP    DEFAULT CURRENT_TIMESTAMP,
    last_seen   TIMESTAMP    NULL DEFAULT NULL,
    comment     TEXT,
    PRIMARY KEY (mac)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS audit_log (
    id           INT UNSIGNED NOT NULL AUTO_INCREMENT,
    action       VARCHAR(16)  NOT NULL,
    mac          VARCHAR(12)  NOT NULL,
    performed_by VARCHAR(64),
    timestamp    TIMESTAMP    DEFAULT CURRENT_TIMESTAMP,
    details      TEXT,
    PRIMARY KEY (id),
    KEY mac (mac),
    KEY timestamp (timestamp)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
