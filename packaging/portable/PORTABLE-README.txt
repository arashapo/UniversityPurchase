UniversityPurchase - Portable package
=====================================

START
-----
Run Start-Portable.bat. On first launch the application creates:
- config\config.env       Private application and database settings
- data\media              Uploaded application files
- data\staticfiles        Collected web assets and Persian font
- data\backups            Encrypted backup files
- data\logs               Reserved log directory

DATABASE REQUIREMENT
--------------------
This package contains the UniversityPurchase application and its Python
runtime dependencies. It does NOT contain a PostgreSQL database server or
the hospital database. PostgreSQL must be installed and running on this
computer or on a reachable database server.

FIRST-TIME CONFIGURATION
------------------------
1. Start the application once. It creates config\config.env with unique
   Django and backup-encryption keys.
2. Stop the application.
3. Edit config\config.env and set DB_PASSWORD to the PostgreSQL password.
4. Set DB_HOST to the PostgreSQL server address.
5. Set DJANGO_ALLOWED_HOSTS to include localhost, 127.0.0.1 and the server's
   LAN IP address.
6. Set DJANGO_CSRF_ORIGINS to include the browser origin, for example
   http://192.168.1.10:8000 (replace with the actual server IP).
7. Start the application again.

SECURITY AND PORTABILITY
------------------------
- Keep config\config.env private. It contains secret keys and database
  credentials. Do not upload it to Git or send it with public builds.
- Keep the entire Portable folder together when moving the application.
- Back up config\config.env separately and securely. Losing
  BACKUP_ENCRYPTION_KEY makes encrypted backup files unrecoverable.
- Keep data\media, data\backups and config\config.env when upgrading the
  application. Replace application files only after a verified backup.
- Do not copy a live PostgreSQL data directory while PostgreSQL is running.
  Move database contents using a tested PostgreSQL backup/restore procedure.
- A copied application folder does not copy PostgreSQL users, databases,
  services, firewall rules or network configuration.
- Do not expose port 8000 directly to the public internet.

BUILD
-----
From the project root, run:
  powershell -NoProfile -ExecutionPolicy Bypass -File .\packaging\portable\BUILD-PORTABLE.ps1

The output is dist\Portable. The package must be tested on a clean Windows
computer with a supported PostgreSQL connection before production use.
