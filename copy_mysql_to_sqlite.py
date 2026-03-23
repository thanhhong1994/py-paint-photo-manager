import mysql.connector
import sqlite3
import os
import dotenv

dotenv.load_dotenv()

# --- Configuration ---
MYSQL_CONFIG = {
    "host": os.getenv("MYSQL_HOST"),
    "user": os.getenv("MYSQL_USER"),
    "password": os.getenv("MYSQL_PASSWORD"),
    "database": os.getenv("MYSQL_DB"),
    "port": int(os.getenv("MYSQL_PORT", 3306)),
}

# Define the path to the database file on the network
DB_BASE_PATH = os.getenv("DB_PATH", "")
SQLITE_DB_PATH = os.path.join(DB_BASE_PATH, "stamps_database.db")


def migrate_data():
    mysql_conn = None
    sqlite_conn = None

    try:
        print("Connecting to MySQL...")
        mysql_conn = mysql.connector.connect(**MYSQL_CONFIG)
        mysql_cursor = mysql_conn.cursor()

        # 1. Fetch all data from MySQL
        print("Fetching data from MySQL 'rubber_stamp' table...")
        mysql_cursor.execute(
            "SELECT part_number, location, box, sub_box FROM rubber_stamp"
        )
        rows = mysql_cursor.fetchall()

        if not rows:
            print("No data found in MySQL to migrate.")
            return

        print(f"Found {len(rows)} records. Preparing SQLite...")

        # 2. Connect to SQLite (creates the file if it doesn't exist)
        sqlite_conn = sqlite3.connect(SQLITE_DB_PATH)
        sqlite_cursor = sqlite_conn.cursor()

        # 3. Create the table in SQLite
        sqlite_cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS rubber_stamp (
                part_number TEXT PRIMARY KEY, 
                location TEXT, 
                box TEXT, 
                sub_box TEXT,
                last_updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """
        )

        # 4. Insert data into SQLite
        # Using 'INSERT OR REPLACE' handles cases where the script is run multiple times
        print("Inserting records into SQLite...")
        sqlite_cursor.executemany(
            """
            INSERT OR REPLACE INTO rubber_stamp (part_number, location, box, sub_box)
            VALUES (?, ?, ?, ?)
        """,
            rows,
        )

        sqlite_conn.commit()
        print("--- Migration Successful! ---")
        print(f"Total records migrated: {len(rows)}")
        print(f"Database saved to: {SQLITE_DB_PATH}")

    except mysql.connector.Error as err:
        print(f"MySQL Error: {err}")
    except sqlite3.Error as err:
        print(f"SQLite Error: {err}")
    except Exception as e:
        print(f"An unexpected error occurred: {e}")

    finally:
        # Close connections
        if mysql_conn and mysql_conn.is_connected():
            mysql_conn.close()
        if sqlite_conn:
            sqlite_conn.close()


if __name__ == "__main__":
    migrate_data()
