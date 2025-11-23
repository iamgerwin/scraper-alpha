#!/usr/bin/env python3
"""
Script to scrape SWC Holiday Spree user data and store in SQLite database.
"""
import sys
import time
import uuid
import os
import sqlite3
from datetime import datetime
from typing import Optional, Dict, Any
from pathlib import Path

try:
    import requests
    import yaml
except ImportError:
    print("Missing required packages. Installing...")
    import subprocess
    subprocess.check_call([sys.executable, "-m", "pip", "install", "requests", "pyyaml"])
    import requests
    import yaml


def load_config(config_path: str = "config.yaml") -> Dict[str, Any]:
    """
    Load configuration from YAML file.

    Args:
        config_path: Path to the configuration file

    Returns:
        Configuration dictionary
    """
    if not os.path.exists(config_path):
        print(f"Error: Configuration file '{config_path}' not found.")
        print("Please copy 'config.yaml.example' to 'config.yaml' and fill in your credentials.")
        sys.exit(1)

    try:
        with open(config_path, 'r') as f:
            config = yaml.safe_load(f)
        return config
    except yaml.YAMLError as e:
        print(f"Error parsing configuration file: {e}")
        sys.exit(1)


def generate_uuid7() -> str:
    """
    Generate a UUID v7 (time-ordered UUID).
    Uses timestamp-based ordering for better database indexing.
    """
    # Get current timestamp in milliseconds
    timestamp_ms = int(datetime.now().timestamp() * 1000)

    # Generate random UUID and modify it to be UUID7-like
    # UUID7 format: timestamp (48 bits) + version (4 bits) + random (12 bits) + variant (2 bits) + random (62 bits)
    random_uuid = uuid.uuid4()
    uuid_int = random_uuid.int

    # Set version to 7 (0111 in binary)
    uuid_int = (uuid_int & ~(0xF000 << 64)) | (0x7000 << 64)

    # Set variant to 10 (RFC 4122)
    uuid_int = (uuid_int & ~(0xC000000000000000)) | (0x8000000000000000)

    # Insert timestamp into the first 48 bits
    uuid_int = (uuid_int & ((1 << 80) - 1)) | (timestamp_ms << 80)

    return str(uuid.UUID(int=uuid_int))


def init_database(db_path: str) -> None:
    """
    Initialize the SQLite database with schema from schema_sqlite.sql.

    Args:
        db_path: Path to the SQLite database file
    """
    schema_file = "schema_sqlite.sql"
    if not os.path.exists(schema_file):
        print(f"Error: Schema file '{schema_file}' not found.")
        sys.exit(1)

    with open(schema_file, 'r') as f:
        schema_sql = f.read()

    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    cursor.executescript(schema_sql)
    conn.commit()
    conn.close()


def fetch_user_data(user_id: int, config: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """
    Fetch user data from the API.

    Args:
        user_id: The user ID to fetch
        config: Configuration dictionary

    Returns:
        User data dictionary or None if request fails
    """
    api_config = config['api']
    url = f"{api_config['base_url']}?{api_config['user_id_param']}={user_id}"

    try:
        response = requests.get(url, timeout=10)
        response.raise_for_status()
        data = response.json()

        if data.get("success") and data.get("user"):
            return data["user"]
        else:
            print(f"No data found for user ID {user_id}")
            return None

    except requests.exceptions.RequestException as e:
        print(f"Error fetching user ID {user_id}: {e}")
        return None
    except ValueError as e:
        print(f"Error parsing JSON for user ID {user_id}: {e}")
        return None


def log_audit_trail(cursor, id_external: int, field_name: str, old_value: Any, new_value: Any, change_type: str) -> None:
    """
    Log changes to the audit_trail table.

    Args:
        cursor: Database cursor
        id_external: External user ID
        field_name: Name of the field that changed
        old_value: Previous value
        new_value: New value
        change_type: Type of change (INSERT or UPDATE)
    """
    try:
        audit_id = generate_uuid7()

        sql = """
            INSERT INTO audit_trail
            (id, id_external, field_name, old_value, new_value, change_type)
            VALUES (?, ?, ?, ?, ?, ?)
        """

        values = (
            audit_id,
            id_external,
            field_name,
            str(old_value) if old_value is not None else None,
            str(new_value) if new_value is not None else None,
            change_type
        )

        cursor.execute(sql, values)
    except Exception as e:
        print(f"Warning: Error logging audit trail: {e}")


def upsert_user_data(cursor, user_data: Dict[str, Any]) -> bool:
    """
    Insert or update user data in the database with audit trail tracking.

    Args:
        cursor: Database cursor
        user_data: User data dictionary

    Returns:
        True if successful, False otherwise
    """
    try:
        id_external = user_data["id"]
        new_full_name = user_data["full_name"]
        new_email = user_data["email_address"]
        new_entries = int(user_data["number_of_entries"])
        new_amount = float(user_data["accumulated_amount"])

        # Check if record exists
        check_sql = """
            SELECT full_name, email_address, number_of_entries, accumulated_amount
            FROM swc_data
            WHERE id_external = ?
        """
        cursor.execute(check_sql, (id_external,))
        existing_record = cursor.fetchone()

        if existing_record:
            # Record exists - perform update and track changes
            old_full_name, old_email, old_entries, old_amount = existing_record

            # Update the record (note: trigger will update updated_at automatically)
            update_sql = """
                UPDATE swc_data
                SET full_name = ?,
                    email_address = ?,
                    number_of_entries = ?,
                    accumulated_amount = ?
                WHERE id_external = ?
            """
            cursor.execute(update_sql, (new_full_name, new_email, new_entries, new_amount, id_external))

            # Track changes in audit trail for monitored fields
            if old_entries != new_entries:
                log_audit_trail(cursor, id_external, 'number_of_entries', old_entries, new_entries, 'UPDATE')

            if float(old_amount) != new_amount:
                log_audit_trail(cursor, id_external, 'accumulated_amount', old_amount, new_amount, 'UPDATE')

            # Also track other field changes
            if old_full_name != new_full_name:
                log_audit_trail(cursor, id_external, 'full_name', old_full_name, new_full_name, 'UPDATE')

            if old_email != new_email:
                log_audit_trail(cursor, id_external, 'email_address', old_email, new_email, 'UPDATE')

            return True
        else:
            # Record doesn't exist - perform insert
            uuid7_id = generate_uuid7()

            insert_sql = """
                INSERT INTO swc_data
                (id, id_external, full_name, email_address, number_of_entries, accumulated_amount)
                VALUES (?, ?, ?, ?, ?, ?)
            """
            cursor.execute(insert_sql, (uuid7_id, id_external, new_full_name, new_email, new_entries, new_amount))

            # Log insert to audit trail
            log_audit_trail(cursor, id_external, 'number_of_entries', None, new_entries, 'INSERT')
            log_audit_trail(cursor, id_external, 'accumulated_amount', None, new_amount, 'INSERT')
            log_audit_trail(cursor, id_external, 'full_name', None, new_full_name, 'INSERT')
            log_audit_trail(cursor, id_external, 'email_address', None, new_email, 'INSERT')

            return True

    except Exception as e:
        print(f"Error upserting user data (ID: {user_data.get('id')}): {e}")
        return False


def main():
    """Main execution function."""
    # Load configuration
    config = load_config()

    # Extract database configuration
    db_config = config['database']
    db_path = db_config.get('path', 'scrape-data.db')

    # Extract scraping configuration
    scraping_config = config['scraping']
    START_ID = scraping_config['start_id']
    MAX_CONSECUTIVE_404 = scraping_config['max_consecutive_404']
    RATE_LIMIT_DELAY = scraping_config['rate_limit_delay']

    print(f"Initializing SQLite database: {db_path}...")

    # Initialize database with schema if needed
    if not os.path.exists(db_path):
        print("Database doesn't exist. Creating with schema...")
        init_database(db_path)

    print("Connecting to database...")

    try:
        # Connect to database
        connection = sqlite3.connect(db_path)
        cursor = connection.cursor()

        print(f"Connected to database: {db_path}")
        print(f"Starting adaptive data scraping (auto-detecting range)...")
        print(f"Stop condition: {MAX_CONSECUTIVE_404} consecutive 404 errors\n")

        success_count = 0
        fail_count = 0
        insert_count = 0
        update_count = 0
        consecutive_404_count = 0
        user_id = START_ID

        while True:
            print(f"Processing user ID {user_id}...", end=" ")

            # Fetch user data from API
            user_data = fetch_user_data(user_id, config)

            if user_data:
                # Reset consecutive 404 counter on success
                consecutive_404_count = 0

                # Check if record exists to determine if it's an insert or update
                check_sql = "SELECT COUNT(*) FROM swc_data WHERE id_external = ?"
                cursor.execute(check_sql, (user_data["id"],))
                record_exists = cursor.fetchone()[0] > 0

                # Upsert into database
                if upsert_user_data(cursor, user_data):
                    connection.commit()
                    if record_exists:
                        print(f"✓ Updated - {user_data['full_name']}")
                        update_count += 1
                    else:
                        print(f"✓ Inserted - {user_data['full_name']}")
                        insert_count += 1
                    success_count += 1
                else:
                    print("✗ Failed to upsert")
                    fail_count += 1
                    consecutive_404_count += 1
            else:
                print("✗ No data")
                fail_count += 1
                consecutive_404_count += 1

                # Check if we should stop
                if consecutive_404_count >= MAX_CONSECUTIVE_404:
                    print(f"\n{'='*60}")
                    print(f"Reached {MAX_CONSECUTIVE_404} consecutive 404 errors.")
                    print(f"Stopping at ID {user_id}. Likely reached end of data.")
                    print(f"{'='*60}")
                    break

            user_id += 1

            # Rate limiting - be nice to the server
            time.sleep(RATE_LIMIT_DELAY)

        print(f"\n{'='*60}")
        print(f"Scraping completed!")
        print(f"ID Range Checked: {START_ID} to {user_id}")
        print(f"Success: {success_count} (Inserted: {insert_count}, Updated: {update_count})")
        print(f"Failed: {fail_count}")
        print(f"Total: {success_count + fail_count}")
        print(f"{'='*60}")

    except sqlite3.Error as e:
        print(f"Database error: {e}")
        sys.exit(1)

    finally:
        if 'cursor' in locals():
            cursor.close()
        if 'connection' in locals():
            connection.close()
            print("\nDatabase connection closed.")


if __name__ == "__main__":
    main()
