# Database

SNMPeye keeps devices, the admin password hash, host agents and metric templates in a database. There are two choices.

| | SQLite (default) | MariaDB or MySQL |
|---|---|---|
| Install | nothing extra | a MariaDB server and `pip install "snmpeye[mysql]"` |
| Good for | one server, up to a few hundred devices and agents | larger networks, or a database you already run and back up |
| Backup | copy one file | your normal database backup |
| Setting | `database = "/var/lib/snmpeye/snmpeye.db"` | `database = "env:SNMPEYE_DATABASE_URL"` |

SNMPeye creates its tables by itself on first start, for either choice.

## Use MariaDB

### 1. Create the database and a user

Run this on the database server as an administrator (replace the names and choose a strong password):

    CREATE DATABASE snmpeye CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
    CREATE USER 'snmpeye'@'%' IDENTIFIED BY 'a-long-random-password';
    GRANT ALL PRIVILEGES ON snmpeye.* TO 'snmpeye'@'%';
    FLUSH PRIVILEGES;

Give the user access only to the `snmpeye` database. Replace `'%'` with the SNMPeye server's address if you can.

### 2. Install the driver on the SNMPeye server

    pip install "snmpeye[mysql]"

The driver is PyMySQL, a pure-Python package. Without it SNMPeye stops with a message that says what to install.

### 3. Put the URL in an environment variable

Keep the password out of the config file:

    export SNMPEYE_DATABASE_URL='mysql://snmpeye:a-long-random-password@db.example.com:3306/snmpeye'

Special characters in the password must be percent-encoded (for example `@` becomes `%40`).

### 4. Point the configuration at it

In `snmpeye.toml`, under `[server]`:

    database = "env:SNMPEYE_DATABASE_URL"

Start SNMPeye as usual. The setup wizard appears only on a new, empty database. An existing SQLite database is not moved automatically; see below.

## Moving existing data from SQLite

SNMPeye does not move data between databases by itself yet. For a small installation the simplest route is to recreate the devices in the UI, which takes a few minutes. Keep the old SQLite file as a backup until you have checked the new setup.

## Checking the database

- The **System check** card on the overview shows the database line: green means SNMPeye can read and write it.
- `snmpeye serve` stops with `database error: ...` if the URL, the password or the driver is wrong.

## Tests

The MariaDB tests run only when you point them at a **test** database. They drop and recreate the SNMPeye tables in it:

    export SNMPEYE_TEST_MYSQL_URL='mysql://snmpeye_test:...@127.0.0.1:3306/snmpeye_test'
    python3 -m unittest tests.test_store_mariadb -v

Never point this at a production database.
