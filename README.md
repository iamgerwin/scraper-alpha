# Scraper Alpha

> First step to learn web scraping and document what can be improved to build a modular, secure scraper platform.

## Overview

This project compares the original MariaDB scraper with a local SQLite tracker for authorized SWC 2026 exports. See [technical notes](API_SCRAPING_ALGORITHM.md) for the security review, data model and scheduling lessons.

## 2026 tracker: try it offline

Use Python 3.11+ on Linux or macOS with SQLite 3.30+. The tracker uses only
the standard library. From the repository root, try this synthetic example
in a fresh checkout:

```sh
mkdir -m 700 data
(umask 077
echo '[{"id":1,"number_of_entries":0,"accumulated_amount":"2999.99"}]' > data/before.json
echo '[{"id":1,"number_of_entries":1,"accumulated_amount":"0.01"}]' > data/after.json
)
python3 track_export.py data/before.json
python3 track_export.py data/after.json
python3 -m unittest discover -s tests -v
```

The baseline is silent. The second import prints
`0 new users, 1 entry changes (net +1 existing entries)`. Replaying it
records another observation silently. Progress-only changes also stay quiet.
A falling entry count is stored, and the summary adds a warning.

Import files in chronological order. Each file must be a nonempty JSON
array with unique positive integer IDs, integer entry counts (0–1,000,000)
and decimal strings for progress (₱0–₱2,999.99, at most two decimal places).
Use pseudonymous IDs and omit profile fields. Keep `data/` private (0700)
and exports private (0600). The tracker ignores extra fields.

Inspect `data/tracker.db` with a SQLite client:

```sql
SELECT * FROM runs ORDER BY id DESC;
SELECT * FROM observations ORDER BY run_id, user_id;
SELECT * FROM history ORDER BY run_id, user_id;
SELECT * FROM leaderboard ORDER BY position, user_id;
```

## Original MariaDB scraper

The remaining setup instructions apply to `scrape_swc_data.py` only.
Use it only with systems and records you have permission to access.

## Features

- **Adaptive Scraping**: Stops after a configurable failure streak; coverage is uncertain
- **Rate Limiting**: Configurable delay between requests to be respectful to servers
- **Audit Trail**: Tracks all data changes (INSERT/UPDATE) for compliance and debugging
- **UUID v7 Support**: Uses time-ordered UUIDs for better database indexing
- **Error Handling**: Graceful handling of network errors and missing data
- **Configuration-Based**: Sensitive data stored in external config files

## Project Structure

```
scraper-alpha/
├── scrape_swc_data.py      # Main scraper script
├── track_export.py         # Offline 2026 importer
├── tracker.sql             # SQLite audit tables and views
├── tests/                  # Synthetic tracker tests
├── config.yaml.example     # Example configuration file
├── schema.sql              # Database schema
├── SCRAPER_SCRIPT_PLAN.md  # Future architecture plan
├── requirements.txt        # Python dependencies
└── README.md              # This file
```

## Prerequisites

- Python 3.7+
- MariaDB or MySQL database
- pip (Python package manager)

## Installation

1. **Clone the repository**
   ```bash
   git clone https://github.com/iamgerwin/scraper-alpha.git
   cd scraper-alpha
   ```

2. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   ```

3. **Set up the database**
   ```bash
   mysql -u root -p -e "CREATE DATABASE IF NOT EXISTS your_database_name CHARACTER SET utf8mb4"
   mysql -u root -p your_database_name < schema.sql
   ```

4. **Configure the scraper**
   ```bash
   cp config.yaml.example config.yaml
   # Edit config.yaml with your database credentials and API endpoint
   ```

## Configuration

Edit `config.yaml` with your settings:

```yaml
database:
  host: localhost
  port: 3306
  user: your_db_user
  password: your_db_password
  database: your_database_name
  charset: utf8mb4

api:
  base_url: https://your-api-endpoint.com/api/get-user-details
  user_id_param: userId

scraping:
  start_id: 1
  max_consecutive_404: 20
  rate_limit_delay: 0.5
```

## Usage

Run the scraper:

```bash
python scrape_swc_data.py
```

The scraper will:
1. Connect to the configured database
2. Start fetching user data from the API (starting from `start_id`)
3. Insert new records or update existing ones
4. Track all changes in the audit trail
5. Stop automatically after encountering consecutive failures

## Database Schema

### `swc_data` Table
Stores scraped user information:
- `id` - UUID v7 primary key
- `id_external` - External user ID from the API
- `full_name` - User's full name
- `email_address` - User's email
- `number_of_entries` - Number of entries
- `accumulated_amount` - Accumulated amount
- `created_at` / `updated_at` - Timestamps

### `audit_trail` Table
Tracks all data changes:
- `id` - UUID v7 primary key
- `id_external` - Related external user ID
- `field_name` - Field that changed
- `old_value` / `new_value` - Before and after values
- `change_type` - INSERT or UPDATE
- `created_at` - When the change occurred

## Features in Detail

### UUID v7 Implementation
Uses timestamp-based UUIDs for better database performance and natural ordering.

### Audit Trail
Every data change is logged with:
- Which field changed
- Old and new values
- Type of change (INSERT/UPDATE)
- Timestamp of change

### Adaptive Scraping
- Automatically detects when to stop (consecutive failures)
- Configurable threshold for stopping
- Tracks progress and statistics

### Rate Limiting
- Configurable delay between requests
- Prevents overwhelming the target server
- Follows best practices for ethical scraping

## Future Improvements

See [SCRAPER_SCRIPT_PLAN.md](SCRAPER_SCRIPT_PLAN.md) for a comprehensive plan to transform this into a production-grade, modular scraping platform with:

- Multiple scraping strategies (sequential, paginated, authenticated, etc.)
- Pluggable storage backends (MySQL, PostgreSQL, MongoDB, CSV, JSON)
- Circuit breakers and fault tolerance
- Self-healing capabilities
- Comprehensive monitoring and observability
- Plugin architecture for extensibility
- Hot configuration reload
- And much more...

## Security Considerations

- Never commit `config.yaml` to version control
- Use strong database passwords
- Limit database user permissions to only required operations
- Review the target website's `robots.txt` and Terms of Service
- Implement appropriate rate limiting

## Best Practices Implemented

- ✅ Configuration files for sensitive data
- ✅ Comprehensive error handling
- ✅ Audit trail for compliance
- ✅ Rate limiting for ethical scraping
- ✅ Structured logging
- ✅ Database transactions for data integrity
- ✅ Documentation and code comments

## Lessons Learned

This project serves as a foundation for understanding:
- Web scraping fundamentals
- Database design and migrations
- Audit trail implementation
- Configuration management
- Error handling and resilience patterns
- Ethical scraping practices

## Contributing

This is a learning project. Suggestions and improvements are welcome!

## Roadmap

- [ ] Add support for multiple data sources
- [ ] Implement retry logic with exponential backoff
- [ ] Add CLI arguments for configuration overrides
- [ ] Create Docker containerization
- [ ] Add comprehensive unit tests
- [ ] Implement checkpoint/resume functionality
- [ ] Add monitoring and alerting
- [ ] Create web dashboard for statistics

## License

MIT License - See LICENSE file for details

## Author

John Gerwin De las Alas

## Acknowledgments

This project is part of a learning journey to build better, more resilient scraping systems.

---

**Note**: Always ensure you have permission to scrape a website and respect their `robots.txt` file and rate limits.
